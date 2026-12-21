#!/usr/bin/env python3
"""Offline release gate; heuristic checks, not a substitute for dedicated secret scanning."""
import argparse, re, subprocess, sys, json, xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
# Only these reviewed release files are allowed in the initial V1.0 package / staged tree.
ALLOW=set('''README.md README.zh-CN.md README.zh-TW.md SECURITY.md .gitignore .githooks/pre-commit config.example.json deploy.py deploy.sh initialize.sh validate.sh schedule.sh foundry-lighthouse-setup-v4.2.sh db/DatabaseSchema.kql db/InitializeDatabase.kql db/ValidateData.kql db/commands.json templates/Dashboard-EN.json templates/Dashboard.zh-CN.json templates/Dashboard.zh-TW.json templates/Foundry-KQL-Writer.json templates/Foundry-Resource-Discovery.json templates/Foundry-Metrics-Collector.json templates/Foundry-Pricing-Refresh.json docs/manual/README.md docs/manual/Pipeline-Manual-Settings.md docs/automatic/README.md docs/Security-Review.md assets/Manual-Deployment-Flow.svg assets/Manual-Deployment-Flow.mmd scripts/security-scan.py'''.split())
PATTERNS={
 'private key':r'-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----',
 'JWT':r'\beyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b',
 'GitHub credential':r'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b',
 'OpenAI-like key':r'\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}\b',
 'AWS credential':r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b',
 'SAS signature':r'(?i)(?:[?&]|\b)sig=[A-Za-z0-9%+/_=-]{15,}',
 'storage key':r'(?i)(?:AccountKey|SharedAccessKey)\s*=\s*[A-Za-z0-9+/=]{30,}',
 'credential assignment':r'''(?i)(?:password|client[_-]?secret|access[_-]?token|refresh[_-]?token|api[_-]?key|account[_-]?key)\s*["']?\s*[:=]\s*["'][A-Za-z0-9_./+=-]{16,}["']''',
 'email / UPN':r'(?<![\w.])[A-Za-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b',
 'ARM subscription path':r'(?i)/subscriptions/[0-9a-f]{8}-[0-9a-f-]{27}',
 'customer Kusto URI':r'(?i)https://(?!example\.|replace-with-current-eventhouse\.)[a-z0-9.-]+\.kusto\.fabric\.microsoft\.com',
}
UUID=r'(?i)\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b'
# Azure's public built-in Reader role ID and an artificial offline-test ID.
PUBLIC_IDS={'acdd72a7-3385-48ef-bd42-f606fba81ae7','11111111-1111-4111-8111-111111111111'}
def dashboard_ids(obj):
    ids=set()
    def walk(v):
        if isinstance(v,dict):
            for k,x in v.items():
                if k=='id' and isinstance(x,str) and re.fullmatch(UUID,x):ids.add(x.lower())
                walk(x)
        elif isinstance(v,list):
            for x in v:walk(x)
    walk(obj);return ids

def main():
    p=argparse.ArgumentParser();p.add_argument('--staged',action='store_true');a=p.parse_args()
    if a.staged:
        paths=subprocess.check_output(['git','ls-files','-z','--cached'],cwd=ROOT).decode().split('\0');paths=sorted(set(filter(None,paths)))
        get=lambda n:subprocess.check_output(['git','show',':'+n],cwd=ROOT)
    else:
        paths=sorted(str(x.relative_to(ROOT)) for x in ROOT.rglob('*') if x.is_file() and '.git' not in x.relative_to(ROOT).parts)
        get=lambda n:(ROOT/n).read_bytes()
    issues=[]; scanned=0
    for n in paths:
        if n not in ALLOW: issues.append((n,'file not in reviewed release allowlist'));continue
        b=get(n);scanned+=1
        if n.endswith('.svg'):
            # Permit only static vector geometry and text. Reject active or remote content.
            if re.search(rb'<!DOCTYPE|<!ENTITY|<\?xml-stylesheet',b,re.I):issues.append((n,'unsafe SVG declaration'));continue
            try:root=ET.fromstring(b)
            except ET.ParseError:issues.append((n,'invalid SVG'));continue
            allowed={'svg','title','desc','g','rect','path','line','polygon','text','tspan'}
            attrs={'viewBox','width','height','x','y','rx','d','x1','x2','y1','y2','points','fill','stroke','stroke-width','stroke-linejoin','stroke-linecap','font-family','font-size','font-weight','text-anchor','dominant-baseline','dy','role','aria-labelledby','id'}
            for node in root.iter():
                if node.tag not in {'{http://www.w3.org/2000/svg}'+tag for tag in allowed} or any(k not in attrs or re.search(r'url\s*\(|https?://|data:|javascript:',v,re.I) for k,v in node.attrib.items()):issues.append((n,'non-static SVG element or attribute'))
        try:s=b.decode('utf-8-sig')
        except UnicodeDecodeError:issues.append((n,'unexpected binary'));continue
        # Scanner literals describe patterns rather than containing credentials; still scan other patterns.
        for label,pattern in PATTERNS.items():
            for match in re.finditer(pattern,s):
                issues.append((n,f'{label} at line {s.count(chr(10),0,match.start())+1}'))
        ids=PUBLIC_IDS.copy()
        if n in {'templates/Dashboard-EN.json','templates/Dashboard.zh-CN.json','templates/Dashboard.zh-TW.json'}:
            d=json.loads(s);ids|=dashboard_ids(d)
            for ds in d['dataSources']:
                if ds.get('clusterUri')!='{{QUERY_URI}}' or ds.get('database')!='{{DATABASE_NAME}}':issues.append((n,'non-placeholder dashboard data source'))
        for x in re.finditer(UUID,s):
            if x.group().lower() not in ids:issues.append((n,f'unapproved UUID at line {s.count(chr(10),0,x.start())+1}'))
        if n=='config.example.json':
            c=json.loads(s)
            if any(not str(c.get(k,'')).startswith('YOUR_CUSTOMER_') for k in ('tenant_id','workspace_id','confirm_workspace_id')) or c.get('protected_workspace_ids')!=[]:issues.append((n,'example includes environment-specific configuration'))
    # Never print secret values, only file names and categories.
    for n,msg in issues:print(f'BLOCK: {n}: {msg}')
    print(f'Scanned {scanned} reviewed files; {len(issues)} finding(s). '+('BLOCK RELEASE' if issues else 'PASS (heuristic only).'))
    return bool(issues)
if __name__=='__main__':sys.exit(main())

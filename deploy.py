#!/usr/bin/env python3
"""Customer-owned Fabric deployment. Standard library + Azure CLI. No credentials persisted."""
import argparse, fcntl, base64, datetime as dt, hashlib, json, os, re, subprocess, sys, time, uuid
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.parse import urlparse
ROOT=Path(__file__).resolve().parent
os.umask(0o077)  # customer config-derived outputs are private by default
FABRIC='https://api.fabric.microsoft.com'
NAMES=['Foundry-KQL-Writer','Foundry-Resource-Discovery','Foundry-Metrics-Collector','Foundry-Pricing-Refresh']
# Select the dashboard language used for automatic deployment.
DASHBOARD_TEMPLATE='Dashboard-EN.json'
DASHBOARD_NAMES={
    'Dashboard-EN.json':'Foundry Usage & Cost Monitoring',
    'Dashboard.zh-CN.json':'Foundry 用量与费用监控',
    'Dashboard.zh-TW.json':'Foundry 用量與費用監控',
}
if DASHBOARD_TEMPLATE not in DASHBOARD_NAMES:raise RuntimeError('Unsupported Dashboard template: '+DASHBOARD_TEMPLATE)
DASHBOARD_TEMPLATES=tuple(DASHBOARD_NAMES)
DASH=DASHBOARD_NAMES[DASHBOARD_TEMPLATE]
EXPECTED_TABLES=['FoundryCollectionRaw','FoundryResourceInventory','FoundryModelPricing','FoundryRetailPricingRaw','FoundryPricingRefreshHistory','FoundryModelMeterMapping']
READONLY={'GET'}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
opener=build_opener(NoRedirect())
class ApiError(RuntimeError):
    def __init__(self,status,body):
        self.status=status; super().__init__(f'HTTP {status}: {redact(body[:1800])}')
def redact(s):
    s=re.sub(r'(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*',r'\1[REDACTED]',str(s))
    s=re.sub(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+','[REDACTED JWT]',s)
    s=re.sub(r'(?i)("(?:accessToken|refreshToken|clientSecret|password|authorization|apiKey|accountKey|token|secret)"\s*:\s*")(?:\\.|[^"\\])*"',r'\1[REDACTED]"',s)
    return s
def guid(s): return str(uuid.UUID(str(s)))
def dump(path,data):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    import tempfile
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n')
        os.replace(name,path)
    finally:
        if os.path.exists(name): os.unlink(name)
def load(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def az(*args):
    p=subprocess.run(['az',*args,'--only-show-errors','-o','json'],capture_output=True,text=True)
    if p.returncode: raise RuntimeError('Azure CLI failed: '+p.stderr.strip()[:1000])
    return json.loads(p.stdout)
def claim(token):
    s=token.split('.')[1];return json.loads(base64.urlsafe_b64decode(s+'='*(-len(s)%4)))
def ensure_url(url,host):
    u=urlparse(url)
    if u.scheme!='https' or u.hostname!=host or u.username or u.password or u.port not in (None,443): raise RuntimeError('Unexpected HTTPS endpoint; refusing to send token')
    return url
class Client:
    def __init__(self,tenant):self.tenant=tenant; self.tokens={}
    def token(self,resource):
        if resource not in self.tokens or self.tokens[resource][1]<time.time()+180:
            t=az('account','get-access-token','--resource',resource,'--query','accessToken')
            c=claim(t)
            if guid(c['tid'])!=self.tenant:raise RuntimeError('Token tenant mismatch; reopen Cloud Shell in customer tenant.')
            self.tokens[resource]=(t,int(c['exp']))
        return self.tokens[resource][0]
    def req(self,method,url,body=None,resource=FABRIC,host='api.fabric.microsoft.com',read=False):
        if url.startswith('/'):url=FABRIC+url
        ensure_url(url,host)
        for i in range(5):
            request=Request(url,method=method,data=None if body is None else json.dumps(body,ensure_ascii=False).encode(),headers={'Authorization':'Bearer '+self.token(resource),'Content-Type':'application/json','Accept':'application/json'})
            try:
                with opener.open(request,timeout=180) as r:
                    raw=r.read();return r.status,r.headers,json.loads(raw) if raw else {}
            except HTTPError as e:
                msg=e.read().decode(errors='replace')
                if (method in READONLY or read or e.code==429) and e.code in (429,500,502,503,504) and i<4:
                    time.sleep(min(120,max(2,int(e.headers.get('Retry-After','5')) if str(e.headers.get('Retry-After','5')).isdigit() else 5)));continue
                raise ApiError(e.code,msg) from None
        raise RuntimeError('Retry exhausted')
    def get(self,url):return self.req('GET',url)[2]
    def paged(self,url):
        results=[]; seen=set()
        while url:
            if url in seen:raise RuntimeError('Repeated continuation URL')
            seen.add(url);obj=self.get(url);results.extend(obj.get('value',[]));url=obj.get('continuationUri')
            if obj.get('continuationToken') and not url:raise RuntimeError('Missing continuationUri; refusing incomplete listing')
        return results
    def create(self,url,body):
        status,h,result=self.req('POST',url,body)
        if status!=202:return result
        op=guid(h['x-ms-operation-id']); print('  LRO:',op,flush=True)
        delay=int(h.get('Retry-After','5')) if str(h.get('Retry-After','5')).isdigit() else 5
        end=time.monotonic()+3600
        while time.monotonic()<end:
            time.sleep(max(1,min(120,delay)))
            _,hh,state=self.req('GET','/v1/operations/'+op)
            if state.get('status')=='Succeeded':return self.get('/v1/operations/'+op+'/result')
            if state.get('status') in ('Failed','Canceled','Cancelled'):raise RuntimeError('Operation failed: '+json.dumps(state,ensure_ascii=False)[:2000])
            delay=int(hh.get('Retry-After','5')) if str(hh.get('Retry-After','5')).isdigit() else 5
        raise RuntimeError('Operation polling timed out; check Fabric before retrying. Operation '+op)

def part(path,data):return {'path':path,'payload':base64.b64encode(json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()).decode(),'payloadType':'InlineBase64'}
def render(obj,values):
    if isinstance(obj,dict):return {k:render(v,values) for k,v in obj.items()}
    if isinstance(obj,list):return [render(v,values) for v in obj]
    if isinstance(obj,str):
        if re.fullmatch(r'\{\{[A-Z_]+\}\}',obj):
            key=obj[2:-2]
            if key not in values:raise RuntimeError('Unbound placeholder: '+obj)
            return values[key]
    return obj

def offline_check():
    vals={k:'11111111-1111-4111-8111-111111111111' for k in ('WORKSPACE_ID','KQL_OBJECT_ID','WRITER_ID','ARM_CONNECTION_ID','FABRIC_CONNECTION_ID','PRICING_CONNECTION_ID')};vals.update(QUERY_URI='https://example.kusto.fabric.microsoft.com',KQL_DATABASE_REFERENCE='FoundryMonitoring',DATABASE_NAME='FoundryMonitoring')
    for n in NAMES:
        p=render(load(ROOT/'templates'/f'{n}.json'),vals);assert p['properties']['concurrency']==1
        assert '[parameters(' not in json.dumps(p)
        def check_activities(acts):
            local={a['name'] for a in acts};assert len(local)==len(acts)
            for a in acts:
                assert all(d['activity'] in local for d in a.get('dependsOn',[])),a['name']
                for k in ('activities','ifTrueActivities','ifFalseActivities'):
                    if k in a.get('typeProperties',{}):check_activities(a['typeProperties'][k])
        check_activities(p['properties']['activities']); print(n,'OK')
    dashboard_counts=None
    for template in DASHBOARD_TEMPLATES:
        d=render(load(ROOT/'templates'/template),vals)
        q={q['id'] for q in d['queries']};pages={p['id'] for p in d['pages']};ds={s['id'] for s in d['dataSources']}
        variables=set()
        for p in d['parameters']:
            variables.update(p[k] for k in ('variableName','beginVariableName','endVariableName') if k in p)
            if p.get('dataSource',{}).get('kind')=='query':assert p['dataSource']['queryRef']['queryId'] in q
        for t in d['tiles']:
            assert t['pageId'] in pages
            if 'queryRef' in t:assert t['queryRef']['queryId'] in q
        for x in d['queries']:
            assert x['dataSource']['dataSourceId'] in ds and set(x.get('usedVariables',[]))<=variables
        counts=(len(d['pages']),len(d['tiles']))
        if dashboard_counts is not None:assert counts==dashboard_counts
        dashboard_counts=counts
        print(template,'OK')
    cmds=load(ROOT/'db'/'commands.json'); assert len(cmds)==35 and dashboard_counts[1]==29
    assert set(re.findall(r'\.create-merge table (\w+)', '\n'.join(cmds)))==set(EXPECTED_TABLES)
    print(f'Offline checks OK: 4 pipelines, {len(cmds)} schema commands, {dashboard_counts[0]} pages, {dashboard_counts[1]} tiles per dashboard. No cloud calls.')

def connections(client,cfg):
    allc=client.paged('/v1/connections'); result={}
    requirements={'arm':('management.azure.com','OAuth2'),'fabric':('api.fabric.microsoft.com','OAuth2'),'pricing':('prices.azure.com','Anonymous')}
    for role,(host,credential) in requirements.items():
        selector=cfg['connections'][role]
        matches=[c for c in allc if c.get('id')==selector or c.get('displayName')==selector]
        if len(matches)!=1:raise RuntimeError(f'{role}: need exactly one matching connection. Use list-connections and set its ID or unique name.')
        c=matches[0]; details=c.get('connectionDetails',{}); creds=c.get('credentialDetails',{}); path=str(details.get('path',''))
        u=urlparse(path)
        expected_path='/api/retail/prices' if role=='pricing' else ''
        if (u.scheme!='https' or u.hostname!=host or u.username or u.password or u.port not in (None,443) or u.query or u.fragment or u.path.rstrip('/')!=expected_path):
            raise RuntimeError(f'{role}: unexpected connection endpoint; verify exact HTTPS host and path in Fabric.')
        if creds.get('credentialType')!=credential:raise RuntimeError(f'{role}: credential type must be {credential}')
        result[role]=guid(c['id']); print('Connection:',role,c.get('displayName'),details.get('type'),path)
    return result

def kusto(client,cfg,uri,db,csl,management=False):
    host=urlparse(uri).hostname
    if not host or not host.endswith('.kusto.fabric.microsoft.com'):raise RuntimeError('Unexpected KQL URI')
    resource=cfg.get('kusto_token_resource','https://kusto.kusto.windows.net');resource=uri if resource=='query_uri' else resource
    if resource not in (uri,'https://kusto.kusto.windows.net','https://kusto.kusto.windows.net/','https://api.kusto.windows.net'):raise RuntimeError('Invalid Kusto token resource')
    path='/v1/rest/mgmt' if management else '/v1/rest/query'
    result=client.req('POST',uri.rstrip('/')+path,{'db':db,'csl':csl},resource=resource,host=host,read=not management or csl.startswith('.show '))[2]
    # Kusto can include errors even in an HTTP 200. Do not silently continue.
    for t in result.get('Tables',[]) if isinstance(result,dict) else []:
        for row in t.get('Rows',[]):
            if any(isinstance(v,dict) and ('OneApiErrors' in v or 'error' in v) for v in row):raise RuntimeError('Kusto returned embedded error: '+str(row)[:1200])
    if isinstance(result,dict) and ('error' in result or 'OneApiErrors' in result):raise RuntimeError('Kusto returned error: '+str(result)[:1200])
    return result

def first_table(result):
    tables=result.get('Tables',[])
    if not tables:raise RuntimeError('No result table returned from Kusto')
    t=tables[0]; cols=[c['ColumnName'] for c in t['Columns']]
    return [dict(zip(cols,r)) for r in t.get('Rows',[])]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['offline-check','list-connections','plan','deploy','validate','initialize','schedule'])
    p.add_argument('config',nargs='?',default=str(ROOT/'config.json'))
    p.add_argument('--apply',action='store_true',help='Explicit opt-in to create target items/run jobs/create schedules')
    args=p.parse_args()
    if args.mode=='offline-check':offline_check();return
    cfg=load(args.config); tenant=guid(cfg['tenant_id']);ws=guid(cfg['workspace_id']);
    if guid(az('account','show')['tenantId'])!=tenant:raise RuntimeError('CLI is not in configured customer tenant')
    client=Client(tenant); prefix='/v1/workspaces/'+ws
    if args.mode=='list-connections':
        for c in client.paged('/v1/connections'):
            print(json.dumps({'displayName':c.get('displayName'),'id':c.get('id'),'type':c.get('connectionDetails',{}).get('type'),'credentialType':c.get('credentialDetails',{}).get('credentialType')},ensure_ascii=False))
        return
    if ws in {guid(x) for x in cfg.get('protected_workspace_ids',[])}:raise RuntimeError('Workspace is protected by local configuration.')
    if guid(cfg['confirm_workspace_id'])!=ws:raise RuntimeError('Explicit confirm_workspace_id must match target workspace_id.')
    if args.mode in ('deploy','initialize','schedule') and not args.apply:raise RuntimeError('This mode creates items/runs jobs; use --apply after plan review.')
    ehname=cfg['eventhouse_name'];db=cfg['database_name'];
    for n in (ehname,db):
        if not re.fullmatch('[A-Za-z0-9_.-]{1,100}',n):raise RuntimeError('Invalid Eventhouse/database name')
    config_fingerprint=hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest()
    statefile=ROOT/'state'/f'{ws}.json'
    # Prevent simultaneous deploy/initialize/schedule processes in this checkout.
    if args.mode in ('deploy','initialize','schedule'):
        statefile.parent.mkdir(parents=True,exist_ok=True)
        lock=open(statefile.with_suffix('.lock'),'a')
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise RuntimeError('Another mutating command is running for this workspace.')
    state=load(statefile) if statefile.exists() else {'workspace_id':ws,'tenant_id':tenant,'items':{},'schema_done':False,'config_fingerprint':config_fingerprint}
    if state.get('tenant_id')!=tenant or state.get('config_fingerprint')!=config_fingerprint:raise RuntimeError('Configuration changed since deployment. Review state; do not silently resume with changed bindings.')
    workspace=client.get(prefix); print('Target:',workspace.get('displayName'),ws,'capacity:',workspace.get('capacityId'))
    if not workspace.get('capacityId'):raise RuntimeError('Workspace has no visible capacity assignment. Assign Fabric capacity before deployment.')
    items=client.paged(prefix+'/items')
    def find(typ,name):
        hits=[i for i in items if i.get('type','').lower()==typ.lower() and i.get('displayName')==name]
        if len(hits)>1:raise RuntimeError('Ambiguous target item: '+name)
        return hits[0] if hits else None
    specs=[('Eventhouse',ehname),('KQLDatabase',db)]+[('DataPipeline',n) for n in NAMES]+[('KQLDashboard',DASH)]
    conns=connections(client,cfg)
    # Detect all collisions before write. Auto-created default KQL database accepted only under owned eventhouse below.
    for typ,name in specs:
        key=typ+':'+name; existing=find(typ,name); owned=state['items'].get(key)
        if owned and (not existing or existing.get('id')!=owned):raise RuntimeError('State item missing or replaced: '+key)
        if existing and not owned:
            if typ=='KQLDatabase' and state['items'].get('Eventhouse:'+ehname):
                info=client.get(prefix+'/kqlDatabases/'+guid(existing['id']))
                if info.get('properties',{}).get('parentEventhouseItemId')!=state['items']['Eventhouse:'+ehname]:raise RuntimeError('Existing database has different parent')
            else:raise RuntimeError('Existing item not created by this kit; no overwrite: '+key)
        print(' ',key, 'reuse recorded' if owned else ('check owned parent' if existing else 'create'))
    if args.mode=='plan': print('Read-only plan complete. No writes performed.');return
    def save():dump(statefile,state)
    def ensure(typ,name,collection,body,allow_default=False):
        nonlocal items
        key=typ+':'+name
        if key in state['items']:return state['items'][key]
        items=client.paged(prefix+'/items');existing=find(typ,name)
        if existing:
            if not allow_default:raise RuntimeError('Item appeared unexpectedly: '+key)
            info=client.get(prefix+'/kqlDatabases/'+guid(existing['id']))
            if info.get('properties',{}).get('parentEventhouseItemId')!=state['items']['Eventhouse:'+ehname]:raise RuntimeError('Database parent mismatch')
            result=existing
        else:
            print('Creating',key,flush=True);result=client.create(prefix+'/'+collection,body)
        item_id=guid(result['id']);state['items'][key]=item_id;save();print('  ID:',item_id,flush=True);return item_id
    if args.mode=='deploy':
        if state.get('connection_ids') and state['connection_ids']!=conns:raise RuntimeError('Connections changed during resume')
        state['connection_ids']=conns;save()
        eid=ensure('Eventhouse',ehname,'eventhouses',{'displayName':ehname,'description':'Customer-owned Foundry monitoring'})
        did=ensure('KQLDatabase',db,'kqlDatabases',{'displayName':db,'creationPayload':{'databaseType':'ReadWrite','parentEventhouseItemId':eid}},allow_default=True)
    else:
        eid=state['items'].get('Eventhouse:'+ehname);did=state['items'].get('KQLDatabase:'+db)
        if not eid or not did or not state.get('schema_done'):raise RuntimeError('Run deploy first')
    info=client.get(prefix+'/kqlDatabases/'+did);props=info['properties']
    if props.get('parentEventhouseItemId')!=eid or props.get('databaseType')!='ReadWrite':raise RuntimeError('Database type or parent mismatch')
    uri=props['queryServiceUri'].rstrip('/');print('KQL Query URI:',uri,flush=True)
    if args.mode=='deploy':
        state['query_uri']=uri;save()
        if not state['schema_done']:
            kusto(client,cfg,uri,db,'.show tables',management=True)
            cmds=load(ROOT/'db'/'commands.json');start=int(state.get('schema_next',0))
            for i,c in enumerate(cmds[start:],start):
                print(f'Schema {i+1}/{len(cmds)}: {c.splitlines()[0][:100]}',flush=True)
                kusto(client,cfg,uri,db,c,management=True);state['schema_next']=i+1;save()
            state['schema_done']=True;save()
        # KQL item references from UI export are ambiguous (database name vs item GUID). Use configurable binding.
        kqlref=cfg.get('kql_database_reference','auto');kqlref=db if kqlref in ('auto','database_name') else did if kqlref=='database_item_id' else kqlref
        kqlobj=cfg.get('kql_activity_object_id','auto');kqlobj=did if kqlobj in ('auto','database_item_id') else guid(kqlobj)
        if kqlref not in (db,did):raise RuntimeError('KQL database reference must be target database name or ID')
        if kqlobj!=did:raise RuntimeError('Explicit KQL object ID is not the target database. Verify binding manually; refusing foreign ID.')
        values={'WORKSPACE_ID':ws,'KQL_OBJECT_ID':kqlobj,'QUERY_URI':uri,'DATABASE_NAME':db,'KQL_DATABASE_REFERENCE':kqlref,'ARM_CONNECTION_ID':conns['arm'],'FABRIC_CONNECTION_ID':conns['fabric'],'PRICING_CONNECTION_ID':conns['pricing']}
        rendered=ROOT/'rendered'/ws
        for name in NAMES:
            if name!=NAMES[0]:values['WRITER_ID']=state['items']['DataPipeline:'+NAMES[0]]
            content=render(load(ROOT/'templates'/f'{name}.json'),values);dump(rendered/f'{name}.json',content)
            ensure('DataPipeline',name,'dataPipelines',{'displayName':name,'definition':{'parts':[part('pipeline-content.json',content)]}})
        dashboard=render(load(ROOT/'templates'/DASHBOARD_TEMPLATE),values);dump(rendered/DASHBOARD_TEMPLATE,dashboard)
        ensure('KQLDashboard',DASH,'kqlDashboards',{'displayName':DASH,'definition':{'format':'JSON','parts':[part('RealTimeDashboard.json',dashboard)]}})
        print('Deployment definitions created. No schedules or jobs started. Inspect KQL linked-service and Dashboard source in UI, then run validate and initialize.');return
    for typ,name in specs:
        if typ in ('DataPipeline','KQLDashboard') and not state['items'].get(typ+':'+name):raise RuntimeError('Deployment incomplete: '+name)
    def query(c):return first_table(kusto(client,cfg,uri,db,c))
    def verify_schema():
        tables=first_table(kusto(client,cfg,uri,db,'.show tables',True));actual={t.get('TableName') for t in tables};missing=set(EXPECTED_TABLES)-actual
        if missing:raise RuntimeError('Missing tables: '+str(missing))
        for f in ['FoundryModelInventory()','FoundryPublishedRetailPrices()','FoundryRetailTokenPrices()','FoundryUsageMinuteNormalizedV2(ago(1h),now())','FoundryUsageMinuteCostV1(ago(1h),now())','FoundryPricingCoverage()']:
            r=query(f+' | count');print(f,r,flush=True)
        print('Schema query smoke test OK (0 rows permitted before initialization).')
    def health():
        inv=query('let R=toscalar(FoundryResourceInventory | where IsComplete==true | top 1 by CollectedAt desc | project RunId); FoundryResourceInventory | where isnotempty(R) and RunId==R and IsComplete==false | summarize by ResourceId=tolower(tostring(Resource.id)) | summarize Resources=countif(isnotempty(ResourceId))')[0]['Resources']
        prices=query('FoundryPublishedRetailPrices() | count')[0]['Count']
        raw=query('let R=toscalar(FoundryCollectionRaw | top 1 by CollectedAt desc | project RunId); FoundryCollectionRaw | where isnotempty(R) and RunId==R | summarize by ResourceId=tolower(tostring(Resource.id)) | summarize Resources=countif(isnotempty(ResourceId))')[0]['Resources']
        print('Current inventory:',inv,'Published price rows:',prices,'Latest raw resource count:',raw)
        if not inv or not prices or raw!=inv:raise RuntimeError('Initial data validation failed; verify runs and binding in Fabric UI before enabling schedule.')
        return True
    if args.mode=='validate':
        verify_schema()
        if state.get('initialized'):health()
        else:print('Initialization not yet recorded. Empty tables are normal.')
        return
    if args.mode=='initialize':
        verify_schema()
        if state.get('initialized'):print('Already initialized; refusing duplicate on-demand runs.');return
        token=claim(client.token(FABRIC));upn=token.get('upn') or token.get('preferred_username') or token.get('unique_name');oid=token.get('oid')
        if not upn or not oid:raise RuntimeError('User token lacks owner identity; run Discovery/Pricing/Metrics manually in Fabric.')
        for name in [NAMES[1],NAMES[3],NAMES[2]]:
            done=state.setdefault('initial_jobs',{}).get(name)
            if done:print('Completed before:',name);continue
            if state.get('pending_job'):raise RuntimeError('A previous job was submitted but not recorded complete. Review state and Fabric Monitor before retrying.')
            iid=state['items']['DataPipeline:'+name];status,h,_=client.req('POST',prefix+f'/items/{iid}/jobs/instances?jobType=Pipeline',{'executionData':{'pipelineName':name,'OwnerUserPrincipalName':upn,'OwnerUserObjectId':oid}})
            loc=h.get('Location');state['pending_job']={'name':name,'location':loc};save()
            if status!=202 or not loc:raise RuntimeError('Unexpected job response; check Monitor')
            print('Running:',name,flush=True);end=time.monotonic()+7200
            while time.monotonic()<end:
                job=client.get(loc);s=job.get('status');print(' ',s,flush=True)
                if s=='Completed':state['initial_jobs'][name]=job.get('id',loc);state.pop('pending_job',None);save();break
                if s in ('Failed','Cancelled','Canceled','Deduped'):raise RuntimeError('Job did not complete: '+str(job.get('failureReason'))[:1000])
                time.sleep(20)
            else:raise RuntimeError('Initial job timed out; check Monitor')
        health();state['initialized']=True;save();print('Initial data verified. Check Dashboard and all connections; schedules remain disabled.');return
    if args.mode=='schedule':
        if not state.get('initialized'):raise RuntimeError('Initialization must complete before schedule. Use initialize or manually set schedules after verification.')
        health(); sc=cfg['schedule'];interval=int(sc['metrics_minutes'])
        if interval<10:raise RuntimeError('V1.0 requires >=10 min for F4 and a validated 15-minute query window. Do not enable 1-minute polling.')
        if interval!=10:raise RuntimeError('V1.0 window is set for 10-minute polling. Modify window deliberately before changing interval.')
        if sc.get('time_zone')!='China Standard Time':raise RuntimeError('V1.0 schedule uses UTC+8; set China Standard Time.')
        tz=dt.timezone(dt.timedelta(hours=8)); now=dt.datetime.now(tz);start=(now+dt.timedelta(minutes=2)).replace(second=0,microsecond=0,tzinfo=None);end=dt.datetime.fromisoformat(sc['end_local'])
        if end<=start:raise RuntimeError('Schedule end date is expired; create updated plan/config first.')
        for name in [NAMES[1],NAMES[3],NAMES[2]]:
            iid=state['items']['DataPipeline:'+name];path=prefix+f'/items/{iid}/jobs/Pipeline/schedules'
            existing=client.paged(path)
            if existing:
                print('Existing schedule(s), not duplicating or changing:',name);continue
            c={'startDateTime':start.isoformat(),'endDateTime':end.isoformat(),'localTimeZoneId':'China Standard Time'}
            if name==NAMES[2]:c.update(type='Cron',interval=interval)
            else:c.update(type='Daily',times=[sc['discovery'] if name==NAMES[1] else sc['pricing']])
            result=client.req('POST',path,{'enabled':True,'configuration':c})[2];print('Schedule created:',name,result.get('id'),flush=True)
            state.setdefault('schedules',{})[name]=result.get('id');save()
        print('Schedule operation finished. Confirm in Fabric UI and set failure notification recipients if needed.')

if __name__=='__main__':
    try:main()
    except Exception as e:print('STOP:',redact(e),file=sys.stderr);sys.exit(1)

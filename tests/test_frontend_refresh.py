"""Regression checks for panel version reloads and live metric repainting."""

import json
import pathlib
import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser


ROOT = pathlib.Path(__file__).resolve().parents[1]


def require_node():
    if shutil.which("node") is None:
        raise unittest.SkipTest(
            "node no está instalado; se omiten pruebas de JavaScript que requieren node"
        )


def git_file(revision, path):
    return subprocess.run(
        ["git", "show", f"{revision}:{path}"], cwd=ROOT,
        check=True, capture_output=True, text=True,
    ).stdout


class ScriptExtractor(HTMLParser):
    """Collect script contents using HTML's case-insensitive tag parsing."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.scripts = []
        self.current_script = None

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.current_script = []

    def handle_data(self, data):
        if self.current_script is not None:
            self.current_script.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.current_script is not None:
            self.scripts.append("".join(self.current_script))
            self.current_script = None


def reload_script(html):
    parser = ScriptExtractor()
    parser.feed(html)
    parser.close()
    for body in parser.scripts:
        if "const installedAtLoad=" in body:
            return body
    raise AssertionError("No se encontró el comprobador de versión del frontend")


def run_reload_check(html, served_version):
    require_node()
    script = reload_script(html)
    harness = r"""
const vm = require('node:vm');
let reloads = 0;
let interval;
const context = {
  AbortSignal: { timeout: () => ({}) },
  fetch: async () => ({ ok: true, json: async () => ({ version: SERVED_VERSION }) }),
  location: { reload: () => { reloads += 1; } },
  window: {},
  sessionStorage: { getItem: () => null, removeItem: () => {}, setItem: () => {} },
  setInterval: fn => { interval = fn; },
  setTimeout: () => 0,
  clearTimeout: () => {},
};
vm.runInNewContext(SCRIPT, context);
(async () => { await interval(); process.stdout.write(String(reloads)); })();
""".replace("SERV ED_VERSION", "SERVED_VERSION")
    # JSON serialization keeps source/version data literal inside the harness.
    harness = harness.replace("SCRIPT", json.dumps(script)).replace(
        "SERVED_VERSION", json.dumps(served_version)
    )
    result = subprocess.run(
        ["node", "-e", harness], cwd=ROOT, check=True,
        capture_output=True, text=True, timeout=5,
    )
    return int(result.stdout)


class FrontendRefreshTests(unittest.TestCase):
    def test_version_indicator_survives_feed_error_and_discloses_unknown_state(self):
        require_node()
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        start = html.index("async function checkPanelVersion(){")
        end = html.index("\n}", start) + 2
        harness = r"""
const vm = require('node:vm');
const classes=new Set();
const button = {hidden:true, disabled:false, textContent:'', title:'', classList:{add(x){classes.add(x)},remove(x){classes.delete(x)},contains(x){return classes.has(x)}}, onclick:null};
const manual = {hidden:true, disabled:false};
const document = {getElementById:id=>id==='sepCopyUpdate'?button:id==='sepCheckUpdateNow'?manual:null};
const context = {
 fetch:async url=>url.startsWith('/version.json')
   ? {ok:true,json:async()=>({version:'1.0.47'})}
   : {ok:true,json:async()=>({status:'error',update_available:false,error:'feed unavailable'})},
 document, location:{protocol:'http:'}, sepAuthenticated:false, window:{}, AbortSignal:{timeout:()=>({})},
};
vm.runInNewContext('('+process.argv[1]+')()',context);
setImmediate(()=>process.stdout.write(JSON.stringify({hidden:button.hidden,text:button.textContent,manualHidden:manual.hidden})));
"""
        state = json.loads(subprocess.run(
            ["node", "-e", harness, html[start:end]], cwd=ROOT, check=True,
            capture_output=True, text=True, timeout=5,
        ).stdout)
        self.assertFalse(state["hidden"], "el indicador no debe desaparecer si falla el feed")
        self.assertIn("No se pudo comprobar", state["text"])

    def test_version_indicator_states_manual_control_and_https_auth_guard(self):
        require_node()
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        start = html.index("async function checkPanelVersion(){")
        end = html.index("\n}", start) + 2
        harness = r"""
const vm = require('node:vm');
const classes=new Set();
const button={hidden:true,disabled:false,textContent:'',title:'',classList:{add(x){classes.add(x)},remove(x){classes.delete(x)},contains(x){return classes.has(x)}},onclick:null};
const manual={hidden:true,disabled:false};
const document={getElementById:id=>id==='sepCopyUpdate'?button:id==='sepCheckUpdateNow'?manual:null};
const values=JSON.parse(process.argv[2]);let i=0;
const context={fetch:async url=>({ok:true,json:async()=>url.startsWith('/version.json')?{version:'1.0.47'}:values}),document,
 location:{protocol:process.argv[3]},sepAuthenticated:process.argv[4]==='true',window:{},AbortSignal:{timeout:()=>({})}};
vm.runInNewContext('('+process.argv[1]+')()',context);
setImmediate(()=>process.stdout.write(JSON.stringify({hidden:button.hidden,disabled:button.disabled,text:button.textContent,manualHidden:manual.hidden,hasClick:typeof button.onclick==='function'})));
"""
        def state(feed, protocol="https:", authenticated=True):
            return json.loads(subprocess.run(
                ["node", "-e", harness, html[start:end], json.dumps(feed), protocol, str(authenticated).lower()],
                cwd=ROOT, check=True, capture_output=True, text=True, timeout=5,
            ).stdout)
        current=state({"status":"ok","update_available":False,"latest":"1.0.47"})
        available=state({"status":"ok","update_available":True,"latest":"1.0.48"})
        version_ahead=state({"status":"ok","update_available":False,"latest":"1.0.48"})
        self.assertIn("Miura Panel al día",current["text"])
        self.assertFalse(current["hidden"])
        self.assertEqual(available["text"],"Nueva versión disponible · Actualizar")
        self.assertFalse(available["hidden"])
        self.assertTrue(available["hasClick"])
        self.assertEqual(version_ahead["text"],"Nueva versión disponible · Actualizar")
        self.assertFalse(available["manualHidden"])
        self.assertTrue(state({"status":"ok","update_available":True,"latest":"1.0.48"},"http:",True)["manualHidden"])
        self.assertTrue(state({"status":"ok","update_available":True,"latest":"1.0.48"},"https:",False)["manualHidden"])

    def test_update_start_is_single_flight_and_progress_failure_reports_rollback(self):
        require_node()
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        launch = html[html.index("async function launchPanelUpdateFromHeader("):html.index("async function detectSepUpdateFailure(){")]
        harness = r"""
const vm=require('node:vm');let calls=0;
const context={window:{__miuraUpdateUI:{running:true}},location:{protocol:'https:',assign(){}},
 fetch:async()=>{calls++;return {ok:true,json:async()=>({})}},sepAuthenticated:true,confirm:()=>true,
 document:{},setSepUpdateProgress(){},showSepUpdateNotice(){}};
vm.runInNewContext(SOURCE+';launchPanelUpdateFromHeader("1.0.48",{hidden:false,disabled:false},"1.0.47")',context);
setImmediate(()=>process.stdout.write(String(calls)));
""".replace("SOURCE", json.dumps(launch))
        self.assertEqual(subprocess.run(["node", "-e", harness], cwd=ROOT, check=True,
                                        capture_output=True, text=True, timeout=5).stdout, "0",
                         "el segundo click no debe iniciar una segunda petición")

        start = html.index("async function detectSepUpdateFailure(){")
        end = html.index("async function checkPanelUpdateNow(){", start)
        failure_script = html[start:end]
        failure_harness = r"""
const vm=require('node:vm');const notice={};const stages=[];let version='1.0.47';
const context={window:{__miuraUpdateUI:{running:true,target:'1.0.48',current:'1.0.47',startedAt:Date.now()-30000,button:{hidden:true,disabled:true}}},
 sepAuthenticated:true,location:{protocol:'https:'},AbortSignal:{timeout:()=>({})},
 fetch:async url=>url.startsWith('/api/admin/state')?{ok:true,json:async()=>({local:{ActiveState:'failed',Result:'exit-code',ExecMainStatus:'1'}})}:{ok:true,json:async()=>({version})},
 setSepUpdateProgress:(stage,label,state)=>stages.push({stage,label,state}),showSepUpdateNotice:text=>notice.text=text,
 document:{getElementById:()=>({hidden:false})},checkPanelVersion(){}};
vm.runInNewContext(SOURCE,context);
context.detectSepUpdateFailure().then(value=>process.stdout.write(JSON.stringify({value,notice:notice.text,stage:stages.at(-1)})));
""".replace("SOURCE", json.dumps(failure_script))
        completed = subprocess.run(["node", "-e", failure_harness], cwd=ROOT, check=False,
                                   capture_output=True, text=True, timeout=5)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertTrue(result["value"])
        self.assertIn("exit-code (código 1)", result["notice"])
        self.assertIn("Rollback verificado", result["notice"])
        self.assertEqual(result["stage"]["stage"], "error")

        running_harness = r"""
const vm=require('node:vm');const progress=[];
const context={window:{__miuraUpdateUI:{running:true,target:'1.0.48',current:'1.0.47',startedAt:Date.now()}},
 sepAuthenticated:true,location:{protocol:'https:'},AbortSignal:{timeout:()=>({})},
 fetch:async()=>({ok:true,json:async()=>({local:{ActiveState:'activating',SubState:'start'}})}),
 setSepUpdateProgress:(...args)=>progress.push(args),showSepUpdateNotice(){},document:{}};
vm.runInNewContext(SOURCE,context);
context.detectSepUpdateFailure().then(value=>process.stdout.write(JSON.stringify({value,progress})));
""".replace("SOURCE", json.dumps(failure_script))
        running = json.loads(subprocess.run(["node", "-e", running_harness], cwd=ROOT, check=True,
                                             capture_output=True, text=True, timeout=5).stdout)
        self.assertFalse(running["value"])
        self.assertIn("Instalador: activating", running["progress"][-1][2])

    def test_update_reconnect_confirms_version_without_full_reload(self):
        require_node()
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        script = reload_script(html)
        harness = r"""
const vm=require('node:vm');let interval,reloads=0,checked=0;const label={textContent:'v1.0.47'};const progress=[];
const context={AbortSignal:{timeout:()=>({})},fetch:async()=>({ok:true,json:async()=>({version:'1.0.48'})}),
 location:{reload:()=>reloads++},window:{__miuraUpdateUI:{running:true,target:'1.0.48',current:'1.0.47'},setSepUpdateProgress:(...args)=>progress.push(args)},
 sessionStorage:{getItem:()=>null,removeItem(){},setItem(){}},setInterval:fn=>interval=fn,setTimeout:()=>0,clearTimeout(){},
 detectSepUpdateFailure:async()=>false,setSepUpdateProgress:(...args)=>progress.push(args),
 document:{querySelector:()=>label},checkPanelVersion:()=>checked++};
vm.runInNewContext(SCRIPT,context);interval().then(()=>process.stdout.write(JSON.stringify({reloads,checked,label:label.textContent,progress,ui:context.window.__miuraUpdateUI})));
""".replace("SCRIPT", json.dumps(script))
        result = json.loads(subprocess.run(["node", "-e", harness], cwd=ROOT, check=True,
                                            capture_output=True, text=True, timeout=5).stdout)
        self.assertEqual(result["reloads"], 0)
        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["label"], "v1.0.48")
        self.assertIsNone(result["ui"])
        self.assertEqual(result["progress"][-1][0], "done")

    def test_authenticated_https_check_and_update_routes_are_not_downgraded(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        checker = html[html.index("async function checkPanelUpdateNow(){"):html.index("async function checkPanelVersion(){")]
        launch = html[html.index("async function launchPanelUpdateFromHeader("):html.index("async function detectSepUpdateFailure(){")]
        self.assertIn("location.protocol!=='https:'||!sepAuthenticated", checker)
        self.assertIn("/api/admin/update-check", checker)
        self.assertIn("X-SEP-CSRF", checker)
        self.assertIn("location.protocol!=='https:'", launch)
        self.assertIn("if(!sepAuthenticated)", launch)
        self.assertIn("/api/admin/update-local", launch)
        self.assertIn("X-SEP-CSRF", launch)

    def test_manual_check_posts_only_with_authenticated_https_csrf(self):
        require_node()
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        start = html.index("async function checkPanelUpdateNow(){")
        end = html.index("async function checkPanelVersion(){")
        checker = html[start:end]
        harness = r"""
const vm=require('node:vm');const calls=[];let notice='';const button={textContent:'↻',disabled:false};let poll=0;
const context={document:{getElementById:()=>button},location:{protocol:process.argv[1]},sepAuthenticated:process.argv[2]==='true',
 sepCsrf:async()=>'csrf-fixture',checkPanelVersion:async()=>{},showSepUpdateNotice:text=>notice=text,
 fetch:async(url,options={})=>{calls.push({url,method:options.method,credentials:options.credentials,csrf:options.headers?.['X-SEP-CSRF']});
   if(url.startsWith('panel-update.json'))return {ok:true,json:async()=>({checked_at:++poll})};
   return {ok:true,json:async()=>({ok:true})};},
 setTimeout:fn=>{fn();return 1},clearTimeout(){}};
vm.runInNewContext(SOURCE,context);context.checkPanelUpdateNow().then(()=>process.stdout.write(JSON.stringify({calls,notice,disabled:button.disabled})));
""".replace("SOURCE", json.dumps(checker))
        def run(protocol, authenticated):
            return json.loads(subprocess.run(
                ["node", "-e", harness, protocol, str(authenticated).lower()],
                cwd=ROOT, check=True, capture_output=True, text=True, timeout=5,
            ).stdout)
        guest=run("http:",False)
        self.assertEqual(guest["calls"],[])
        admin=run("https:",True)
        posts=[call for call in admin["calls"] if call.get("method")=="POST"]
        self.assertEqual(len(posts),1)
        self.assertEqual(posts[0]["url"],"/api/admin/update-check")
        self.assertEqual(posts[0]["credentials"],"same-origin")
        self.assertEqual(posts[0]["csrf"],"csrf-fixture")

    def test_update_offer_never_downgrades_installed_semver(self):
        require_node()
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        start = html.index("async function checkPanelVersion(){")
        end = html.index("\n}", start) + 2
        harness = r"""
const vm = require('node:vm');
const classes = new Set();
const btn = { hidden: true, disabled: false, textContent: '', title: '', classList: { add(x){classes.add(x)}, remove(x){classes.delete(x)}, contains(x){return classes.has(x)} }, onclick: null };
const document = { getElementById: id => id === 'sepCopyUpdate' ? btn : null };
const installed = process.argv[1], offered = process.argv[2];
const context = {
  fetch: async url => url.startsWith('/version.json')
    ? { ok: true, json: async () => ({version: installed}) }
    : { ok: true, json: async () => ({status:'ok',update_available:true,latest:offered}) },
  document, location: {protocol:'https:'}, sepAuthenticated: true, window: {}, AbortSignal:{timeout:()=>({})},
};
vm.runInNewContext('('+process.argv[3]+')()', context);
setImmediate(()=>process.stdout.write(JSON.stringify({hidden:btn.hidden,disabled:btn.disabled,text:btn.textContent})));
"""
        for installed, offered, should_offer in (
            ("1.0.40", "1.0.39", False), ("1.0.40", "1.0.40", False),
            ("1.0.40", "1.0.41", True), ("1.0.9", "1.0.10", True),
            ("1.0.40", "1.00.41", False),
        ):
            result = subprocess.run(
                ["node", "-e", harness, installed, offered, html[start:end]], cwd=ROOT,
                check=True, capture_output=True, text=True, timeout=5,
            )
            state = json.loads(result.stdout)
            self.assertEqual(not state["hidden"] and not state["disabled"], should_offer, state)

    def test_https_session_indicator_uses_readable_admin_status(self):
        require_node()
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        start = html.index("fetch('admin-status.json?")
        end = html.index("fetch('fleet-role.json?", start)
        harness = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const link = { hidden: true };
const requests = [];
const context = {
  $: selector => { assert.equal(selector, '#sepAdminLink'); return link; },
  location: { protocol: 'https:', hostname: 'panel.example.test', port: '8767', href: 'https://panel.example.test:8767/' },
  URL,
  fetch: async url => {
    requests.push(url);
    const data = url.startsWith('admin-status.json?') ? { enabled: true, url: 'https://panel.example.test:8767/configuracion' }
      : { authenticated: true, account: 'owner@example.test' };
    return { ok: true, json: async () => data };
  },
  document: { body: { classList: { remove() {} } } },
  sepAuthenticated: false,
  sepRenderServers() {},
  checkPanelVersion() {},
};
vm.runInNewContext(process.argv[1], context);
setImmediate(() => {
  assert.ok(requests[0].startsWith('admin-status.json?'));
  assert.equal(requests[1], '/api/admin/status');
  assert.equal(link.hidden, false);
  assert.equal(link.textContent, '👤 Sesión: owner@example.test');
  assert.equal(link.href, 'https://panel.example.test:8767/configuracion');
  assert.equal(context.sepAuthenticated, true);
});
"""
        subprocess.run(["node", "-e", harness, html[start:end]], cwd=ROOT, check=True,
                       capture_output=True, text=True, timeout=5)

    def test_script_extractor_handles_case_and_attributes(self):
        html = '<SCRIPT type="text/javascript">const installedAtLoad=\'x\';</SCRIPT>'
        self.assertIn("const installedAtLoad=", reload_script(html))

    def test_historical_version_watcher_characterizes_v1034_v1036_v1037(self):
        require_node()
        # v1.0.34's baked-in version matches the endpoint, but .36 and .37
        # retained 1.0.35 and reload every time the page is loaded.
        cases = (
            ("db917c3", "1.0.34", 0),
            ("v1.0.36", "1.0.36", 1),
            ("v1.0.37", "1.0.37", 1),
        )
        for revision, served, expected_reloads in cases:
            with self.subTest(revision=revision):
                self.assertEqual(
                    run_reload_check(git_file(revision, "index.html"), served),
                    expected_reloads,
                )

    def test_candidate_watcher_matches_endpoint_and_does_not_reload(self):
        version = json.loads((ROOT / "version.json").read_text())["version"]
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        baked_version = re.search(r"const installedAtLoad='([^']+)'", reload_script(html))
        self.assertIsNotNone(baked_version)
        self.assertEqual(baked_version.group(1), version)
        self.assertEqual(run_reload_check(html, version), 0)

    def test_live_render_updates_nodes_and_skips_unchanged_disk_and_chart_markup(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        render = re.search(r"function renderLive\(l\)\{(.*?)\n\}\nasync function loadDockerVersions", html, re.S)
        self.assertIsNotNone(render)
        body = render.group(1)
        self.assertNotIn("$('#metrics').innerHTML", body)
        self.assertIn("ensureLiveMetricCards()", body)
        self.assertIn("setHtmlIfChanged($('#disks'),diskMarkup)", body)
        self.assertIn("setHtmlIfChanged($('#sepUnmountedDisks'),hiddenMarkup)", body)
        self.assertIn("const chartValuesChanged=!last||chartFields.some(key=>last[key]!==l[key])", body)
        self.assertIn("chartRefreshDue", body)
        self.assertLess(body.index("liveHistory.push(l)"), body.index("if(chartValuesChanged||chartRefreshDue)"))

    def test_rendering_same_live_payload_twice_causes_no_second_dom_write(self):
        require_node()
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        source = re.search(
            r"(function ensureLiveMetricCards\(\)\{.*?\n\})\nasync function loadDockerVersions",
            html, re.S,
        )
        self.assertIsNotNone(source)
        harness = r"""
const vm = require('node:vm');
const stats = { writes: 0, charts: 0 };
class Element {
  constructor() { this.dataset = {}; this.style = new Proxy({}, {set: (obj,key,value) => { if (obj[key] !== value) stats.writes++; obj[key]=value; return true; }}); this.children = new Map(); this.__html = ''; this.__text = ''; this.__class = ''; }
  set innerHTML(value) { stats.writes++; this.__html = value; }
  get innerHTML() { return this.__html; }
  set textContent(value) { if (this.__text !== String(value)) { stats.writes++; this.__text = String(value); } }
  get textContent() { return this.__text; }
  set className(value) { if (this.__class !== value) { stats.writes++; this.__class = value; } }
  get className() { return this.__class; }
  querySelector(selector) { if (!this.children.has(selector)) this.children.set(selector, new Element()); return this.children.get(selector); }
  querySelectorAll() { return []; }
}
const roots = new Map();
const get = selector => { if (!roots.has(selector)) roots.set(selector, new Element()); return roots.get(selector); };
const context = {
  $: get, slowData: {}, liveHistory: [], MAX_POINTS: 300,
  CHART_REFRESH_EVERY: 30, liveSampleCount: 0, lastChartRenderSample: 0, stats,
  hb: value => String(value), pctState: () => 'ok', tempState: () => 'ok',
  formatUptime: () => '1 h 0 min', esc: value => String(value),
  baseDiskDevice: value => value, sepDiskName: value => value, sepDiskKey: value => value,
  bindLiveDiskActions: () => {}, svgChart: () => { stats.charts++; stats.writes++; },
};
context.sample = SAMPLE;
vm.runInNewContext(SOURCE + '\nrenderLive(sample); const first={...stats}; const n1=liveHistory.length; renderLive(sample); const second={...stats}; liveHistory=Array.from({length:300},()=>sample); liveHistory[2]={...sample,cpu:8}; renderLive(sample); const fullIdentical={...stats}; for(let i=0;i<28;i++)renderLive(sample); result={first,second,fullIdentical,windowCharts:stats.charts,windowHistory:liveHistory.length,history:n1+1,n1};', context);
process.stdout.write(JSON.stringify(context.result));
""".replace("SOURCE", json.dumps(source.group(1))).replace("SAMPLE", json.dumps({
            "cpu": 9, "ram": 21, "ram_used": 210, "ram_total": 1000,
            "cpu_temp": 42, "nvme_temp": 39, "load1": 0.1, "load5": 0.2,
            "load15": 0.3, "uptime_seconds": 3600, "swap_total": 0,
            "swap_used": 0, "swap_percent": 0, "rx_mbps": 1.1,
            "tx_mbps": 0.5, "iface": "eth0", "disks": [],
        }))
        result = subprocess.run(
            ["node", "-e", harness], cwd=ROOT, check=False,
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        stats = json.loads(result.stdout)
        self.assertEqual(stats["second"]["writes"], stats["first"]["writes"])
        self.assertEqual(stats["second"]["charts"], stats["first"]["charts"])
        self.assertEqual(stats["history"], stats["n1"] + 1)
        self.assertEqual(stats["fullIdentical"]["charts"], stats["second"]["charts"])
        self.assertEqual(stats["windowCharts"], stats["fullIdentical"]["charts"] + 3)
        self.assertEqual(stats["windowHistory"], 300)


if __name__ == "__main__":
    unittest.main()

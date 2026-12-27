"""EDDY AGENT - AI business agent (Flask + SQLite + React + Bootstrap + Gemini)."""
import json
import os
import sqlite3
import ssl
import urllib.error
import urllib.request

from flask import Flask, abort, jsonify, request

FOLDER = os.environ.get("ANDROID_PRIVATE") or os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(FOLDER, "eddy_agent.db")
KEY_FILE = os.path.join(FOLDER, "gemini.key")
MODEL = "gemini-3.5-flash-lite"
SYSTEM = ("You are Eddy Agent, the business assistant of Eddy Yung Media. "
          "Help with client acquisition, speaking engagements and brand "
          "partnerships. Use the tools to save and update leads and tasks. "
          "Never claim you saved something unless a tool confirmed it. "
          "You cannot send messages; draft them for the user to send.")

app = Flask(__name__)


def sql(query, *args):
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    with con:
        rows = [dict(r) for r in con.execute(query, args)]
    con.close()
    return rows


sql("CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY, name TEXT, "
    "note TEXT, status TEXT DEFAULT 'new')")
sql("CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT, "
    "done INTEGER DEFAULT 0)")


def add_lead(name, note=""):
    sql("INSERT INTO leads(name,note) VALUES(?,?)", name, note)
    return "Lead saved"


def update_lead(lead_id, status):
    if not sql("SELECT 1 FROM leads WHERE id=?", lead_id):
        return "No lead with that id"
    sql("UPDATE leads SET status=? WHERE id=?", status, lead_id)
    return "Lead updated"


def add_task(title):
    sql("INSERT INTO tasks(title) VALUES(?)", title)
    return "Task saved"


def complete_task(task_id):
    if not sql("SELECT 1 FROM tasks WHERE id=?", task_id):
        return "No task with that id"
    sql("UPDATE tasks SET done=1 WHERE id=?", task_id)
    return "Task completed"


def view_records():
    return {"leads": sql("SELECT * FROM leads"),
            "tasks": sql("SELECT * FROM tasks")}


TOOLS = {f.__name__: f for f in
         (add_lead, update_lead, add_task, complete_task, view_records)}


def declare(tool, description, required=(), **props):
    item = {"name": tool, "description": description}
    if props:
        item["parameters"] = {
            "type": "object", "required": list(required),
            "properties": {k: {"type": v} for k, v in props.items()}}
    return item


DECLARATIONS = [
    declare("add_lead", "Save a potential client", ["name"],
            name="string", note="string"),
    declare("update_lead", "Change a lead's status", ["lead_id", "status"],
            lead_id="integer", status="string"),
    declare("add_task", "Save a to-do", ["title"], title="string"),
    declare("complete_task", "Mark a task done", ["task_id"],
            task_id="integer"),
    declare("view_records", "List all leads and tasks with their ids"),
]


def read_key():
    try:
        with open(KEY_FILE) as f:
            return f.read().strip()
    except OSError:
        return ""


def ask_gemini(contents):
    body = {"system_instruction": {"parts": [{"text": SYSTEM}]},
            "contents": contents,
            "tools": [{"functionDeclarations": DECLARATIONS}]}
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{MODEL}:generateContent",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "x-goog-api-key": read_key()})
    try:
        import certifi
        context = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        context = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=180, context=context) as res:
        return json.load(res)["candidates"][0]["content"]


def run_agent(history):
    contents = [{"role": "model" if m["role"] == "agent" else "user",
                 "parts": [{"text": m["text"]}]} for m in history[-12:]]
    for _ in range(5):
        reply = ask_gemini(contents)
        parts = reply.get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls:
            return "".join(p.get("text", "") for p in parts
                           if not p.get("thought")) or "No answer. Try again."
        contents.append(reply)
        results = []
        for call in calls:
            try:
                output = TOOLS[call["name"]](**call.get("args", {}))
            except Exception as error:
                output = f"Tool failed: {error}"
            item = {"name": call["name"], "response": {"result": output}}
            if "id" in call:
                item["id"] = call["id"]
            results.append({"functionResponse": item})
        contents.append({"role": "user", "parts": results})
    return "I stopped after several steps. Please check your records."


@app.before_request
def only_this_phone():
    if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
        abort(403)
    if request.method == "POST" and not request.is_json:
        abort(400)


@app.get("/")
def home():
    return PAGE


@app.get("/api/state")
def state():
    return jsonify(has_key=bool(read_key()), **view_records())


@app.post("/api/key")
def save_key():
    with open(KEY_FILE, "w") as f:
        f.write(str(request.json.get("key", "")).strip())
    return jsonify(ok=True)


@app.post("/api/chat")
def chat():
    try:
        return jsonify(reply=run_agent(request.json["history"]))
    except urllib.error.HTTPError as error:
        return jsonify(reply=f"Gemini error {error.code}. Check your key "
                             "or wait if you hit the free limit.")
    except Exception as error:
        return jsonify(reply=f"Something went wrong: {error}")


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Eddy Agent</title>
<link href="https://cdnjs.cloudflare.com/ajax/libs/bootstrap/5.3.3/css/bootstrap.min.css" rel="stylesheet">
<style>
body{background:#101216;color:#eee}.gold{color:#f2b705}
.btn-gold{background:#f2b705;color:#101216;font-weight:600}
.msg{white-space:pre-wrap;border-radius:16px;padding:10px 14px;margin:8px 0;max-width:88%}
.user{background:#f2b705;color:#101216;margin-left:auto}.agent{background:#1d2129}
.list-group-item{background:#1d2129;color:#eee;border-color:#333}
</style></head><body><div id="root" class="container py-3" style="max-width:640px;color:#fff"><h3>Loading Eddy Agent...</h3><p>If this stays, check your internet and refresh.</p></div>
<script>
window.addEventListener("error", function(e){
  var what = e.message || ("Could not load " + (e.target.src || e.target.href));
  var p = document.createElement("p");
  p.style.cssText = "color:#ffb4a9;padding:12px";
  p.textContent = "ERROR: " + what;
  document.body.prepend(p);
}, true);
</script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/react/18.3.1/umd/react.production.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/react-dom/18.3.1/umd/react-dom.production.min.js"></script>
<script>
const h = React.createElement, useState = React.useState;
const post = (url, data) => fetch(url, {method:"POST",
  headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)}).then(r => r.json());

function App(){
  const [data,setData] = useState({leads:[],tasks:[],has_key:true});
  const [msgs,setMsgs] = useState([{role:"agent",text:"Hello! Tell me about a new client or a task."}]);
  const [text,setText] = useState(""), [busy,setBusy] = useState(false);
  const [tab,setTab] = useState("Chat"), [key,setKey] = useState("");
  const load = () => fetch("/api/state").then(r => r.json()).then(setData);
  React.useEffect(() => { load(); }, []);

  async function send(){
    if(!text.trim() || busy) return;
    const next = [...msgs, {role:"user", text}];
    setMsgs(next); setText(""); setBusy(true);
    try {
      const res = await post("/api/chat", {history: next.slice(1)});
      setMsgs([...next, {role:"agent", text:res.reply}]);
    } catch(e) {
      setMsgs([...next, {role:"agent", text:"Connection failed. Try again."}]);
    }
    setBusy(false); load();
  }

  const input = (value, set, hint, go, label, type) => h("div",{className:"input-group my-2"},
    h("input",{className:"form-control", type:type||"text", value, placeholder:hint,
      onChange:e => set(e.target.value), onKeyDown:e => e.key==="Enter" && go()}),
    h("button",{className:"btn btn-gold", onClick:go, disabled:busy}, label));

  const list = (items, show) => items.length
    ? h("ul",{className:"list-group"}, items.map(i =>
        h("li",{key:i.id, className:"list-group-item"}, show(i))))
    : h("p",null,"Nothing saved yet.");

  return h("div",null,
    h("h3",{className:"gold fw-bold"},"EDDY AGENT"),
    !data.has_key && input(key, setKey, "Paste your Gemini API key",
      () => post("/api/key",{key}).then(() => { setKey(""); load(); }), "Save", "password"),
    h("div",{className:"btn-group w-100 mb-2"}, ["Chat","Leads","Tasks"].map(t =>
      h("button",{key:t, className:"btn "+(tab===t?"btn-gold":"btn-outline-light"),
        onClick:() => setTab(t)}, t))),
    tab==="Chat" && h("div",null,
      msgs.map((m,i) => h("div",{key:i, className:"msg "+m.role}, m.text)),
      busy && h("div",{className:"msg agent"},"Working..."),
      input(text, setText, "Message your agent", send, "Send")),
    tab==="Leads" && list(data.leads, l => l.id+". "+l.name+" ("+l.status+") "+(l.note||"")),
    tab==="Tasks" && list(data.tasks, t => (t.done?"\u2705 ":"\u274c ")+t.title));
}
ReactDOM.createRoot(document.getElementById("root")).render(h(App));
</script></body></html>"""

if __name__ == "__main__":
    print("Open http://127.0.0.1:5000 in Chrome")
    app.run(host="127.0.0.1", port=5000)

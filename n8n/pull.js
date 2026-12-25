// The Mac asks: anything new? It gets the waiting messages, and leaves tomorrow's script here so that it is sent even if the Mac sleeps.
const s = $getWorkflowStaticData('global'), q = $input.first().json;
if (!s.key || q.headers?.['x-worker-key'] !== s.key) return [{json: {code: 401, body: {error: 'not paired'}}}];
const b = q.body ?? {}, all = s.events ?? [], left = all.filter((e) => e.seq > (b.seen ?? 0));
if (left.length !== all.length) s.events = left;
if (JSON.stringify(b.next ?? null) !== JSON.stringify(s.next ?? null)) s.next = b.next ?? null;
if (Date.now() - (s.lastPull ?? 0) > 60000) s.lastPull = Date.now();       // written rarely, so it cannot collide with a new message
return [{json: {code: 200, body: {events: left}}}];

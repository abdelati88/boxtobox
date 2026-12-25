// Nine o'clock: send the script that the Mac left here.
const s = $getWorkflowStaticData('global'), today = $now.setZone('Africa/Cairo').toISODate();
if (!s.key || s.sentDay === today) return [];
s.sentDay = today;
const n = s.next, html = (t) => String(t ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
if (!n) {
  const off = Date.now() - (s.lastPull ?? 0) > 6 * 3600000;
  return [{json: {chat: '__OWNER__', pressable: false, text: off ? '☀️ مش قادر أبعت سكريبت النهارده، لأن الماك مقفول من فترة. افتحه واكتب "جديد".' : '☀️ مفيش حلقة جاهزة لسه النهارده. المصنع بيحاول يكتب واحدة كل ساعتين. اكتب "جديد" كمان شوية.'}}];
}
s.next = null;
s.seq = Math.max(Date.now(), (s.seq ?? 0) + 1);
s.events = [...(s.events ?? []), {seq: s.seq, type: 'sent', id: n.id}];
return [{json: {chat: '__OWNER__', text: html(n.text), pressable: true, b: n.buttons.flat()}}];

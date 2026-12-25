// Every message and button press lands here. Only the owner is heard. Real work waits in a list until the Mac picks it up.
const OWNER = '__OWNER__', PAGE = 'http://localhost:8799', MB = 1024 * 1024;
const s = $getWorkflowStaticData('global');
const u = $input.first().json, q = u.callback_query, m = u.message ?? {};
if (String((q?.from ?? m.from ?? {}).id ?? '') !== OWNER || (m.chat && m.chat.type !== 'private')) return [];
if ((s.updates ?? []).includes(u.update_id)) return [];                    // Telegram sometimes repeats itself
s.updates = [...(s.updates ?? []), u.update_id].slice(-20);

const add = (e) => { s.seq = Math.max(Date.now(), (s.seq ?? 0) + 1); s.events = [...(s.events ?? []), {seq: s.seq, ...e}].slice(-50); };
const asleep = Date.now() - (s.lastPull ?? 0) > 180000;
const out = {chat: OWNER, callback: q?.id ?? '', toast: '', text: ''};
const nap = '💤 الماك شكله مقفول. افتحه، وأنا هبدأ لوحدي.';

if (q) {
  const d = String(q.data ?? '');
  if (d.startsWith('pair:')) {
    const p = s.pairing, yes = Boolean(p) && d === 'pair:' + p.code && Date.now() - p.at < 600000;
    if (yes) { s.key = p.key; s.lastPull = Date.now(); }
    s.pairing = null;
    out.toast = yes ? 'اتربط' : 'اتلغى';
    out.text = yes ? '✅ الماك اتربط بالبوت.\n\nاكتب "جديد" وأنا أبعتلك أول سكريبت. وبعد كده هيجيلك واحد كل يوم الساعة 9.' : 'اتلغى. محدش اتربط.';
  } else {
    add({type: 'button', data: d});
    out.toast = asleep ? 'وصل. هنفّذها أول ما الماك يفتح' : 'تمام';
  }
} else {
  const v = m.video ?? m.video_note ?? (/^video\//.test(m.document?.mime_type ?? '') ? m.document : null);
  if (v && v.file_size > 20 * MB) {
    out.text = `الفيديو ${Math.round(v.file_size / MB)} ميجا، وتليجرام مش بيخلّي البوت ينزّل أكتر من 20.\n\nابعته كفيديو عادي مش File، أو سجّل من الماك: ${PAGE}`;
  } else if (v) {
    add({type: 'video', file_id: v.file_id});
    out.text = 'وصلني التسجيل ✓' + (asleep ? '\n\n' + nap : ' هبعتلك الحلقة أول ما تخلص.');
  } else if (/\.json$/i.test(m.document?.file_name ?? '')) {
    add({type: 'document', file_id: m.document.file_id});
    if (asleep) out.text = nap;
  } else if (m.text && !/^\/start/.test(m.text)) {
    add({type: 'text', text: m.text.slice(0, 500)});
    if (asleep) out.text = nap;
  } else if (m.text) {
    out.text = s.key ? 'أهلًا 👋 اكتب "جديد" وأنا أبعتلك سكريبت دلوقتي.' : 'أهلًا 👋 أنا بوت Box to Box. ناقص بس تربطني بالماك.';
  } else {
    out.text = 'ابعتلي فيديو وانت بتقرا السكريبت، أو اكتب "جديد".';
  }
}
return [{json: out}];

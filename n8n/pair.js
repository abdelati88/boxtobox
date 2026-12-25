// A new Mac wants to work with this bot. Nothing happens until the owner presses yes in Telegram.
const s = $getWorkflowStaticData('global'), b = $input.first().json.body ?? {};
if (!/^[\w-]{40,100}$/.test(b.key ?? '')) return [{json: {ok: false, code: 400, body: {error: 'bad key'}}}];
if (s.pairing && Date.now() - s.pairing.at < 15000) return [{json: {ok: false, code: 429, body: {error: 'wait a few seconds'}}}];
const code = String(Math.floor(100000 + Math.random() * 900000)), name = String(b.name ?? 'Mac').replace(/[^\p{L}\p{N} ._-]/gu, '').slice(0, 40);
s.pairing = {key: b.key, code, at: Date.now()};
return [{json: {ok: true, code: 200, body: {code}, chat: '__OWNER__', text: `🔗 جهاز اسمه "${name}" عايز يشتغل مع البوت.\n\nالرقم اللي المفروض يكون ظاهر على الماك: ${code}\n\nلو هو نفس الرقم، دوس أيوه.`,
  b: [{text: '✅ أيوه، ده الماك بتاعي', data: 'pair:' + code}, {text: '❌ لأ', data: 'pair:no'}]}}];

// The Mac proves who it is with the key that the owner approved in Telegram. Then its message is made ready for Telegram.
const s = $getWorkflowStaticData('global'), item = $input.first(), q = item.json;
if (!s.key || q.headers?.['x-worker-key'] !== s.key) return [{json: {ok: false, code: 401}}];
const b = q.body ?? {}, html = (t) => String(t ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const buttons = (typeof b.buttons === 'string' ? JSON.parse(b.buttons || '[]') : b.buttons ?? []).flat();
return [{json: {ok: true, code: 200, chat: '__OWNER__', text: html(b.text), caption: html(b.caption).slice(0, 1024), pressable: buttons.length === 2, b: buttons, file_id: b.file_id ?? ''}, binary: item.binary}];

#!/usr/bin/env python3
"""Writes the n8n workflow from the code in n8n/*.js.

  python3 n8n/build_workflow.py                                                      -> n8n/box-to-box.template.json (safe to share)
  python3 n8n/build_workflow.py <owner chat id> <secret word> <credential id> <out>  -> the real file for your n8n (never commit it)

The credential id matters: without it n8n picks another Telegram bot by itself when a step is opened.
Read it in n8n under Credentials > Box to Box Bot > Details.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HTML = {'parse_mode': 'HTML', 'appendAttribution': False, 'disable_web_page_preview': True}


def build(owner='OWNER_CHAT_ID', slug='SECRET_WORD', credential='CREDENTIAL_ID'):
    bot = {'telegramApi': {'id': credential, 'name': 'Box to Box Bot'}}
    nodes, links = [], {}

    def add(name, kind, version, x, y, params, **more):
        nodes.append(dict(parameters=params, id=f'b2b-{len(nodes) + 1:02d}', name=name, type=f'n8n-nodes-base.{kind}', typeVersion=version, position=[x, y], **more))
        return name

    def code(name, file, x, y):
        with open(os.path.join(HERE, file), encoding='utf-8') as f:
            return add(name, 'code', 2, x, y, {'jsCode': f.read().replace('__OWNER__', owner)})

    def link(a, b, out=0):
        ports = links.setdefault(a, {'main': []})['main']
        while len(ports) <= out:
            ports.append([])
        ports[out].append({'node': b, 'type': 'main', 'index': 0})

    def hook(name, path, y):
        return add(name, 'webhook', 2, 0, y, {'httpMethod': 'POST', 'path': f'{slug}/{path}', 'responseMode': 'responseNode', 'options': {}}, webhookId=f'b2b-{path}')

    def when(name, left, x, y):
        cond = {'id': 'c', 'leftValue': left, 'rightValue': '', 'operator': {'type': 'boolean', 'operation': 'true', 'singleValue': True}}
        return add(name, 'if', 2.2, x, y, {'conditions': {'options': {'version': 2, 'leftValue': '', 'caseSensitive': True, 'typeValidation': 'strict'}, 'conditions': [cond], 'combinator': 'and'}, 'options': {}})

    def telegram(name, x, y, params, **more):
        return add(name, 'telegram', 1.2, x, y, params, credentials=bot, **more)

    def buttons(*rows):
        """rows of button numbers, for example (0,), (1, 2). The words come from the message itself."""
        key = lambda n: {'text': f'={{{{ $json.b[{n}].text }}}}', 'additionalFields': {'callback_data': f'={{{{ $json.b[{n}].data }}}}'}}
        return {'replyMarkup': 'inlineKeyboard', 'inlineKeyboard': {'rows': [{'row': {'buttons': [key(n) for n in r]}} for r in rows]}}

    def message(name, x, y, *rows):
        return telegram(name, x, y, {'chatId': '={{ $json.chat }}', 'text': '={{ $json.text }}', **(buttons(*rows) if rows else {}), 'additionalFields': dict(HTML)})

    def answer(name, x, y, body, status='={{ $json.code }}'):
        return add(name, 'respondToWebhook', 1.1, x, y, {'respondWith': 'json', 'responseBody': body, 'options': {'responseCode': status}})

    # 1. he writes or presses something
    t = add('Telegram Trigger', 'telegramTrigger', 1.2, 0, 0, {'updates': ['message', 'callback_query'], 'additionalFields': {}}, webhookId='b2b-telegram', credentials=bot)
    r = code('Read Update', 'read_update.js', 240, 0)
    b = when('Button?', '={{ $json.callback !== "" }}', 480, -100)
    a = telegram('Answer Button', 720, -100, {'resource': 'callback', 'queryId': '={{ $json.callback }}', 'additionalFields': {'text': '={{ $json.toast }}'}}, onError='continueRegularOutput')
    w = when('Has Reply?', '={{ $json.text !== "" }}', 480, 100)
    i = message('Instant Reply', 720, 100)
    link(t, r), link(r, b), link(r, w), link(b, a), link(w, i)
    # 2. nine o'clock
    d = add('Every Day 9:00', 'scheduleTrigger', 1.2, 0, 320, {'rule': {'interval': [{'triggerAtHour': 9}]}})
    p = code("Today's Script", 'morning.js', 240, 320)
    x = when('Script Ready?', '={{ $json.pressable }}', 480, 320)
    link(d, p), link(p, x), link(x, message('Send Script', 720, 280, (0, 1)), 0), link(x, message('Say Why Not', 720, 400), 1)
    # 3. the Mac asks for news
    h = hook('Mac: Pull', 'pull', 560)
    c = code('Hand Over', 'pull.js', 240, 560)
    link(h, c), link(c, answer('Give Events', 480, 560, '={{ JSON.stringify($json.body) }}'))
    # 4. the Mac sends a message, 5. a video, 6. asks for a file
    for y, path, label in ((800, 'send', 'Send'), (1040, 'video', 'Video'), (1280, 'file', 'File')):
        h = hook(f'Mac: {label}', path, y)
        c = code(f'Check Key ({label})', 'check_key.js', 240, y)
        ok = when(f'Known Mac? ({label})', '={{ $json.ok }}', 480, y)
        no = answer(f'Refuse ({label})', 720, y + 110, '{"error":"not paired"}')
        if path == 'send':
            x = when('With Buttons?', '={{ $json.pressable }}', 720, y)
        elif path == 'video':
            x = telegram('Send Video', 720, y, {'operation': 'sendVideo', 'chatId': '={{ $json.chat }}', 'binaryData': True, 'binaryPropertyName': 'video', **buttons((0,), (1, 2)),
                                               'additionalFields': {'caption': '={{ $json.caption }}', 'parse_mode': 'HTML', 'width': '={{ Number($("Mac: Video").first().json.body.width) || 1080 }}', 'height': '={{ Number($("Mac: Video").first().json.body.height) || 1920 }}'}})
        else:
            x = telegram('Get File', 720, y, {'resource': 'file', 'fileId': '={{ $json.file_id }}'})
        done = add('Give File', 'respondToWebhook', 1.1, 960, y, {'respondWith': 'binary', 'options': {}}) if path == 'file' else answer(f'Done ({label})', 1200 if path == 'send' else 960, y, '{"ok":true}', 200)
        link(h, c), link(c, ok), link(ok, x, 0), link(ok, no, 1)
        if path == 'send':
            for port, m in enumerate((message('Send With Buttons', 960, y - 60, (0, 1)), message('Send Text', 960, y + 60))):
                link(x, m, port), link(m, done)
        else:
            link(x, done)
    # 7. a new Mac asks to be connected
    h = hook('Mac: Pair', 'pair', 1520)
    c = code('New Mac', 'pair.js', 240, 1520)
    ok = when('Ask Owner?', '={{ $json.ok }}', 480, 1520)
    link(h, c), link(c, answer('Tell Mac', 480, 1660, '={{ JSON.stringify($json.body) }}')), link(c, ok), link(ok, message('Is This Your Mac?', 720, 1520, (0,), (1,)))
    # 8. the script read aloud
    h = hook('Mac: Voice', 'voice', 1960)
    c = code('Check Key (Voice)', 'check_key.js', 240, 1960)
    ok = when('Known Mac? (Voice)', '={{ $json.ok }}', 480, 1960)
    x = telegram('Send Voice', 720, 1960, {'operation': 'sendAudio', 'chatId': '={{ $json.chat }}', 'binaryData': True, 'binaryPropertyName': 'audio',
                                           'additionalFields': {'caption': '={{ $json.caption }}', 'parse_mode': 'HTML', 'performer': 'Box to Box', 'title': '={{ $json.text }}'}})
    link(h, c), link(c, ok), link(ok, x, 0), link(ok, answer('Refuse (Voice)', 720, 2070, '{"error":"not paired"}'), 1), link(x, answer('Done (Voice)', 960, 1960, '{"ok":true}', 200))
    for k, (text, y, tall, wide) in enumerate((('## 1 · رسايلك وزرايرك\nأي حاجة تكتبها أو تدوسها بتوصل هنا. البوت بيسمعك انت بس.', -260, 480, 960), ('## 2 · سكريبت كل يوم 9 الصبح\nبيتبعت حتى لو الماك مقفول.', 230, 260, 960), ('## 3 · الماك بيسأل: فيه جديد؟', 480, 230, 720),
                                                  ('## 4 · الماك بيبعتلك رسالة أو فيديو، أو بيطلب تسجيلك', 710, 720, 1460), ('## 5 · ربط ماك جديد\nمفيش جهاز بيتربط غير لما تدوس أيوه.', 1450, 370, 960),
                                                  ('## 6 · السكريبت مسموع\nالماك بيقراه بصوت إنجليزي عشان تسمع النبرة.', 1870, 380, 1220))):
        nodes.append(dict(parameters={'content': text, 'height': tall, 'width': wide, 'color': [5, 4, 6, 7, 3, 2][k]}, id=f'b2b-note-{k + 1}', name=f'Note {k + 1}', type='n8n-nodes-base.stickyNote', typeVersion=1, position=[-60, y]))
    return dict(name='Box to Box Factory', nodes=nodes, connections=links, pinData={}, settings={'executionOrder': 'v1', 'timezone': 'Africa/Cairo', 'saveDataSuccessExecution': 'none', 'saveManualExecutions': False})


if __name__ == '__main__':
    if len(sys.argv) == 5:
        out, flow = sys.argv[4], build(*sys.argv[1:4])
    else:
        out, flow = os.path.join(HERE, 'box-to-box.template.json'), build()
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(flow, f, ensure_ascii=False, indent=2)
    print(out, len(flow['nodes']), 'nodes')

"""The part of the bot that talks about the football pages: who we follow, what they talk about, and "make an episode of this topic".
The reading and sorting itself is in tools/auto/watch.py."""
import os
import re
import sys
import threading
import time

from common import ROOT, Stop, save

sys.path.insert(1, os.path.join(ROOT, 'tools', 'auto'))
import watch

FRESH = 12 * 3600                                    # a list of ideas that is younger than this is shown at once


class Analysts:
    """Mixed into worker.Factory."""

    def analysts_said(self, text):
        """True when the message was about the analysts."""
        word, _, rest = text.strip().partition(' ')
        low, rest = word.lower(), rest.strip()
        if low in ('أفكار', 'افكار', 'ideas', '/ideas'):
            self.show_ideas()
        elif low in ('فكرة', 'فكره', 'idea') and re.fullmatch(r'\d{1,2}', rest.translate(DIGITS)):
            self.want_idea(int(rest.translate(DIGITS)))
        elif low in ('موضوع', 'topic', '/topic') and rest or re.match(r'https?://', low):                  # a link alone is enough: he saw something and wants it in our way
            self.want_topic(rest if not low.startswith('http') else text.strip())
        elif low in ('مصادر', 'المصادر', 'sources', '/sources'):
            self.line.say(sources_text())
        elif low in ('تابع', 'follow') and rest:
            s = watch.add(rest.split()[0])
            self.line.say(f'✓ بتابع {s["name"]} ({watch.KINDS[s["kind"]]}) من دلوقتي.' + (' محتاج مفتاح تويتر الأول، اكتب "تويتر".' if s['kind'] == 'x' and not watch.x_key() else ''))
        elif low in ('شيل', 'unfollow') and re.fullmatch(r'\d{1,2}', rest.translate(DIGITS)):
            n = int(rest.translate(DIGITS))
            if not 1 <= n <= len(watch.following()):
                raise Stop('الرقم ده مش في القايمة. اكتب "مصادر" وشوف الأرقام.')
            self.line.say(f'✓ شلت {watch.drop(n)["name"]}.')
        elif low in ('تويتر', 'twitter', 'x', 'إكس', 'اكس'):
            self.line.say(X_ON if watch.x_key() else X_OFF)
        else:
            return False
        return True

    def analysts_health(self):
        """For http://localhost:8799/status: what every source gave the last time."""
        q, ideas = watch._read('state.json', {}), watch._read('ideas.json', dict(at=0, ideas=[]))
        return dict(minutes_ago=round((time.time() - q['at']) / 60) if q.get('at') else None, sources={f'{s["name"]} ({s["kind"]})': s['problem'] or s['items'] for s in q.get('said', {}).values()},
                    x=bool(watch.x_key()), ideas=[dict(idea=x['idea'], kind=x.get('kind'), strength=x['strength'], rich=x.get('rich'), match=x['match'], by=watch.names(x)) for x in ideas['ideas']])

    def show_ideas(self, fresh=False):
        q = watch._read('ideas.json', dict(at=0, ideas=[]))
        if not fresh and time.time() - q['at'] > FRESH and self.make('ideas', asked=True):
            return self.line.say('🔎 بشوف الصفحات بتتكلم عن إيه الأيام دي. دقيقتين وهبعتلك.')
        some = q['ideas'][:9]
        if not some:
            return self.line.say('مفيش موضوع جديد دلوقتي. جرّب بكرة.')
        self.s['ideas'] = [x['id'] for x in some]
        self.keep()
        rows = '\n\n'.join(f'{i}. {watch.SORTS.get(x.get("kind"), "⚽️")} {x["ar"]}\n({x["row"] + ". " if x["row"] else ""}من: {"، ".join(watch.names(x)[:4])})' for i, x in enumerate(some, 1))
        self.line.say(f'💡 الصفحات بتتكلم عن إيه الأيام دي:\n\n{rows}\n\nاكتب "فكرة 1" وأنا أكتبها حلقة بطريقتنا، أو "طويل 1" لو عايزها الفيديو الطويل.')

    def want_idea(self, n):
        known = self.s.get('ideas', [])
        if not 1 <= n <= len(known):
            return self.line.say('اكتب "أفكار" الأول، واختار رقم من القايمة.')
        if self.make('idea', known[n - 1], asked=True):
            self.line.say('🧠 بدوّر على التفاصيل وبكتب الحلقة بطريقتنا. بياخد من 3 لـ 15 دقيقة، وهبعتهالك أول ما تخلص.')
        else:
            self.line.say('بكتب حلقة دلوقتي. أول ما تخلص اطلب اللي بعدها.')

    def want_topic(self, text):
        """Something that he saw or thought of himself."""
        if self.make('topic', text[:600], asked=True):
            self.line.say('🧠 تمام. بقرا الموضوع، وبدوّر على مقالات تأكده، وبكتبه بطريقتنا. بياخد من 3 لـ 15 دقيقة.')
        else:
            self.line.say('بكتب حلقة دلوقتي. أول ما تخلص ابعته تاني.')

    def keep_x_key(self, token):
        """From http://localhost:8799/x, on this Mac only. The first round tells him whether it works."""
        if not re.fullmatch(r'[\w%\-.~+/=]{50,300}', token):
            raise Stop('ده مش شكل المفتاح. انسخ الـ Bearer Token كله من صفحة تويتر، وجرّب تاني.')
        save(watch.KEY, dict(token=token))
        os.chmod(watch.KEY, 0o600)

        def first():
            state = watch._read('state.json', {})
            if state:
                save(os.path.join(watch.HOME, 'state.json'), dict(state, x_day=''))
            watch.refresh(force=True)
            x = watch._read('state.json', {}).get('said', {}).get('x', {})
            self.line.say(f'🐦 تويتر اشتغل ✓ قريت {x["items"]} بوست من المحللين.' if x.get('items') else '⚠️ المفتاح اتحفظ بس تويتر مردش' + (f': {x["problem"]}' if x.get('problem') else '.') + f'\nاتأكد إن فيه رصيد في حساب المطورين.')
        threading.Thread(target=first, daemon=True).start()


DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')
X_ON = f'🐦 تويتر شغال. بقرا أهم {watch.X_POSTS} بوست في اليوم من حسابات المحللين. اكتب "مصادر" وشوفهم.'
X_OFF = (f'🐦 تويتر مش بيسيب برنامج يقرا منه ببلاش. الطريق الرسمي بفلوس: حوالي نص سنت للبوست. المصنع هيقرا أهم {watch.X_POSTS} بوست في اليوم بالكتير، يعني حوالي 6 دولار في الشهر.\n\n'
         'عايزه؟ من الماك افتح http://localhost:8799/x وفيها الخطوات.\nومن غيره كل حاجة شغالة: نفس المحللين تقريبًا بتابعهم من يوتيوب ومواقعهم و Bluesky.')


def sources_text():
    all_, said = watch.following(), watch._read('state.json', {}).get('said', {})
    out = [f'👀 بتابع {len(all_)} مصدر:']
    for kind, label in watch.KINDS.items():
        rows = [f'{i}. {s["name"]}' + (' ⚠️' if said.get(watch.ident(s), {}).get('problem') else '') for i, s in enumerate(all_, 1) if s['kind'] == kind]
        if rows:
            out.append(f'\n{label}' + (' (لسه محتاج مفتاح، اكتب "تويتر")' if kind == 'x' and not watch.x_key() else '') + ':\n' + '\n'.join(rows))
    return '\n'.join(out) + '\n\nعايز تضيف حد؟ اكتب "تابع" وبعدها اللينك. عايز تشيل؟ اكتب "شيل" وبعدها الرقم.'


X_PAGE = '''<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>تويتر</title>
<style>body{font:500 18px/1.9 -apple-system,"SF Arabic",Arial,sans-serif;background:#07090f;color:#fff2df;max-width:640px;margin:0 auto;padding:40px 24px}h1{font-size:27px}a{color:#ffae74}li{margin:8px 0}
input{width:100%;font:16px monospace;direction:ltr;padding:14px;border-radius:12px;border:1px solid #35415c;background:#121828;color:#fff2df;margin:10px 0}button{font:800 18px inherit;background:#ffae74;color:#07090f;border:0;border-radius:12px;padding:14px 28px;cursor:pointer}p{color:#a9b7c9}</style>
<h1>ربط تويتر بالمصنع</h1><p>ده الطريق الرسمي من تويتر، وبفلوس: حوالي نص سنت للبوست. المصنع بيقرا 40 بوست في اليوم بالكتير.</p>
<ol><li>افتح <a href="https://console.x.com" target="_blank" rel="noopener">console.x.com</a> وادخل بحسابك.</li><li>اشحن رصيد صغير، وحط حد أقصى للصرف في الشهر.</li><li>اعمل App جديد، وانسخ الـ Bearer Token.</li><li>الصقه هنا. بيتحفظ على الماك ده بس.</li></ol>
<form method="post" action="/x"><input type="password" name="token" autocomplete="off" placeholder="Bearer Token" aria-label="Bearer Token" required><button>احفظه</button></form></html>'''

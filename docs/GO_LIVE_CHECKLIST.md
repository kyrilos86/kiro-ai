# خطوات التشغيل الفعلي (اللي لازم تعملها إنت)

الكود والاختبارات جاهزين. التلات حاجات دي محتاجة حسابات بتاعتك، وبعد ما تخلصهم تقدر تكتب في LinkedIn إنهم شغالين **بجد**.

## 0) جهّز المشروع على GitHub
1. اعمل repo جديد على GitHub (Public)، وارفع محتوى المجلد. تأكد إن `.env` مش مرفوع (موجود في `.gitignore`).
2. شوف إن تبويب **Actions** عمل ✅ على الـ CI (ده بيشغّل الاختبارات وبيبني الـ Docker image لأول مرة، وده اللي ماتجربش عندي).

## 1) ولّد المفاتيح السرية
```bash
python -c "import secrets;print(secrets.token_urlsafe(48))"   # ده SECRET_KEY
```
اختار `ADMIN_EMAIL` و`ADMIN_PASSWORD` قوي (12+ حرف). ده حساب الأدمن الحقيقي.

## 2) اختبر Claude الحقيقي (10 دقايق)
1. ادخل console.anthropic.com واعمل API key، وحط حد صرف شهري صغير (مثلًا 5$) من Billing.
2. في `.env` محليًا: `ANTHROPIC_API_KEY=...` و `ENABLE_DEMO=true` وشغّل `uvicorn kiro.main:app --reload`.
3. ادخل Demo as Member، افتح #eng-ops واسأل "When is the launch review?".
4. **النجاح** = الـ label فوق بقى `CLAUDE LIVE` والرد مش بيبدأ بـ `[DEMO MODE`. ورد من الذاكرة (Friday at 10 AM).
5. لو ظهر خطأ 502: بص على لوج الـ terminal، هتلاقي رد Anthropic الحقيقي. لو الموديل مش متاح لحسابك غيّر `ANTHROPIC_MODEL`.
6. اسأل في #support نفس السؤال. **لازم** الرد ما يذكرش Friday (ده دليل العزل).

## 3) Slack الحقيقي (30 دقيقة)
1. اعمل workspace مجاني على slack.com لو معندكش، واعمل channel اسمه `#eng-ops`.
2. لازم يكون التطبيق منشور على HTTPS الأول (اعمل خطوة 4 قبل دي)، لأن Slack بيحتاج Request URL عام.
3. api.slack.com/apps ← Create New App ← From manifest ← الصق `docs/slack-app-manifest.yml` بعد ما تبدّل `YOUR-APP-URL` بعنوان تطبيقك.
4. Install to Workspace. من **OAuth & Permissions** انسخ `Bot User OAuth Token` (يبدأ بـ `xoxb-`) ← ده `SLACK_BOT_TOKEN`.
5. من **Basic Information** انسخ `Signing Secret` ← ده `SLACK_SIGNING_SECRET`.
6. حطهم الاتنين في Environment بتاع الاستضافة وأعد التشغيل. من **Event Subscriptions** لازم تشوف **Verified ✓** (ده بيثبت إن التوقيع شغال).
7. في Slack: اكتب `/invite @KIRO` في #eng-ops. وللحصول على Channel ID: كليك يمين على القناة ← View channel details ← آخر الصفحة (`C0123…`).
8. في KIRO ← Demo as Admin (أو حساب الأدمن الحقيقي) ← Admin ← حط الـ ID جنب #eng-ops ← Link.
9. في Slack اكتب: `@KIRO when is the launch review?`
10. **النجاح** = رد في thread خلال ثواني. صوّر الشاشة، وده دليلك.
11. جرّب قناة Slack تانية مش مربوطة: المفروض يرد "not linked".

## 4) النشر (Render، 20 دقيقة)
1. render.com ← New ← **Blueprint** ← اختار الـ repo (هيقرا `render.yaml` وينشئ الـ web service وقاعدة PostgreSQL).
2. املأ المتغيرات اللي `sync: false`: `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `ANTHROPIC_API_KEY` (اختياري)، والـ Slack (بعد خطوة 3).
3. انتظر الـ build. افتح `https://اسم-تطبيقك.onrender.com/healthz` المفروض يرجع `{"status":"ok"...}`.
4. الخطة المجانية بتنام بعد فترة خمول، وأول فتحة بتاخد حوالي نص دقيقة. اذكر ده للـ Recruiter أو افتحه قبل المقابلة.
5. ملحوظة: قاعدة بيانات Render المجانية بتنتهي بعد فترة محددة، فتحقق من حدودها الحالية في موقعهم قبل ما تعتمد عليها.
6. بدائل لو حبيت: Fly.io أو Railway (نفس الـ Dockerfile، وحط نفس المتغيرات).

## 5) حماية الـ Live Demo العام
- خلّي `DAILY_LLM_CAP` صغير (50). لما يخلص يرجع Demo Mode تلقائيًا ومش هتتصرف فلوس زيادة.
- لو مش عايز أي تكلفة: سيب `ANTHROPIC_API_KEY` فاضي. التطبيق هيشتغل Demo Mode واضح، وفيديو Claude الحقيقي تحطه من تسجيلك المحلي.
- جدّد بيانات الديمو من وقت للتاني: امسح قاعدة البيانات وأعد التشغيل.

## 6) ماذا تكتب على LinkedIn (بصدق)
اكتب بس اللي جربته في الخطوات فوق. مثال بعد ما تنجح كلها:

> بنيت KIRO AI: مساعد ذكي للفرق (FastAPI + Claude API + Slack). كل قناة ليها ذاكرة مستقلة، وصلاحيات Admin/Member، وبوت Slack بيرد في threads. المشروع عليه 54 اختبار backend وإختبار browser end-to-end وCI على GitHub Actions. [رابط الديمو] [رابط GitHub]

لو Slack لسه ماتجرّبش، شيل جملة Slack من البوست. المشروع كويس حتى من غيرها، والاختبارات بتثبت المنطق.

## 7) أسئلة المقابلة المتوقعة (جاوب عنها من الكود)
- ليه 404 مش 403 للقنوات؟ (ما يكشفش وجودها)
- ليه الـ Slack بيرد في background؟ (Slack بتطلب رد خلال 3 ثواني، والـ retries بتتفلتر بـ event_id)
- إيه اللي بيمنع فاتورة Claude تكبر؟ (الـ daily cap والـ rate limit)
- إيه حدود المشروع؟ (قسم Known limitations في الـ README: migrations وRedis وغيرها)

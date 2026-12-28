# Telegram analiz

Telegram **kanallari** va **chatlari** uchun statistika va tahlil vositasi.
Faqat Python standart kutubxonasidan foydalanadi: `pip install` ham, API kalit ham kerak emas.

Ikki xil manba bilan ishlaydi:

| Manba | Nima beradi |
|---|---|
| **Ochiq kanal** (`@kanal` yoki `t.me/kanal`) | ko'rishlar soni, ERR, reaksiyalar, eng yaxshi soat, TOP postlar, post turlari samaradorligi, tavsiyalar |
| **Telegram Desktop eksporti** (`result.json`) | guruh/shaxsiy chat: ishtirokchilar, faollik, javob tezligi, so'zlar, media |

## O'rnatish

Python 3.10+ kerak.

```bash
git clone https://github.com/abdulazizcoder0901/Telegram-analiz.git
cd Telegram-analiz
```

Ixtiyoriy: `telegram-analiz` buyrug'ini o'rnatish uchun `pip install -e .`.

## 1. Ochiq kanalni tahlil qilish

```bash
python -m telegram_analiz @junior_ITacademy --tz +5 --html junior_academy.html --json junior_academy.json
```

* `--limit 2000` — nechta oxirgi postni yig'ish (standart 1000)
* `--tz +5` — vaqtlarni Toshkent vaqtida ko'rsatish (standart: kompyuteringiz vaqt zonasi)
* `--delay 1` — sahifalar orasidagi pauza (Telegram cheklamasligi uchun)
* `--period 30` (`this_month`, `last_month`, `7`, `14`…), `--month 2026-10` yoki `--from 2026-01-01 --to 2026-03-31` — davr bo'yicha filtr
* `--type video_file` — post turi bo'yicha filtr (`text`, `photo`, `video_file`, `video_message`, `poll`, …; takrorlash mumkin)

Ma'lumot `https://t.me/s/<kanal>` ochiq veb-sahifasidan olinadi, shuning uchun faqat
**ochiq (public)** kanallar ishlaydi va internetda `t.me` ochilishi kerak.

**Oflayn variant:** brauzerda `https://t.me/s/junior_ITacademy` sahifasini oching, pastga
aylantiring, `Ctrl+S` bilan saqlang:

```bash
python -m telegram_analiz --saved-html sahifa.html --name junior_ITacademy --tz +5 --html hisobot.html
```

### Kanal hisobotida nimalar bor

* Obunachilar, o'rtacha/mediana/maks ko'rishlar, **ERR** (o'rtacha ko'rish ÷ obunachilar)
* Reaksiya darajasi (reaksiyalar ÷ ko'rishlar)
* Chiqarilgan **soat** va **hafta kuni** bo'yicha o'rtacha ko'rish (eng yaxshi vaqt)
* **Post turi** (rasm, video, matn, so'rovnoma…) va **matn uzunligi** bo'yicha samaradorlik
* Oylar bo'yicha ko'rishlar trendi (oxirgi 2 kundagi "pishmagan" postlarsiz)
* Eng ko'p / eng kam ko'rilgan va eng ko'p reaksiya olgan postlar (havolalari bilan)
* Heshteglar, @eslatmalar, havola domenlari, ko'p ishlatilgan so'zlar, emoji
* Avtomatik **tavsiyalar**

## Veb-versiya (Vercel)

Sayt ochilganda (`/`) to'g'ridan-to'g'ri **@junior_ITacademy** dashboardi chiqadi
(`telegram_analiz/history.py` dagi `CHANNEL`; bazadagi tarix eski nom `junior_academy` kalitlarida qoladi). Boshqa kanal: `/api/analyze?channel=@kanal&limit=300&tz=+5`,
JSON uchun `&format=json`.
Tepada panel: Bugun / Kecha / 7 / 14 / 30 kun / Shu oy / O'tgan oy / "O'tgan oyda shu sana" tugmalari,
oy va sanalar oralig'i bitta davr tugmasida (oylar + kalendar), post turi va **↻ Yangilash**. Ko'rsatkichlar solishtirish davriga nisbatan
↑/↓ bilan chiqadi (shu oy → o'tgan oyning shu sanasigacha, tugagan oy → oldingi oy, N kun → oldingi N kun).
URL parametrlari: `preset=7|14|30|today|yesterday|this_month|last_month|all`, `month=2026-10`,
`from=2026-10-01&to=2026-10-15`, `type=photo`, `refresh=1`.

Ma'lumot har 5 daqiqada yangilanadi; ochiq sahifa ham shu vaqtda o'zi yangilanadi.
**↻ Yangilash** postlarni shu zahoti qaytadan yig'adi va `?v=<vaqt>` ga yo'naltiradi — shundan keyingi
barcha tugma va filtrlar aynan shu yangi ma'lumotni ko'rsatadi.
Sayt tanlangan davr va solishtirish davrini qamrash uchun kerakli postlarni o'zi yig'adi
(bitta so'rovda ~45 soniya, 2 500 tagacha post).

```bash
npx vercel deploy --prod
```

## Obunachilar statistikasi saytda (Vercel)

Saytning "Asosiy" bo'limi tepasida **Obunachilar** qismi: hozirgi son (Telegram'dagidek o'zgarish bilan),
oy/davr boshida va oxirida, qo'shilgan, chiqib ketgan, sof o'zgarish, bildirishnoma yoqilganlar,
post boshiga ko'rish/ulashish/reaksiya, jami obunachilar grafigi, kunlik qo'shilgan/chiqqan grafigi
va jadvali, yangi obunachilar manbasi. Ma'lumot Telegram admin statistikasidan har 5 daqiqada olinadi.

Sozlash (bir marta):

1. https://my.telegram.org → **API development tools** → `api_id` va `api_hash`.
2. Vercel → **telegram-analiz → Settings → Environment Variables** ga qo'shing (Production):
   `TG_API_ID`, `TG_API_HASH` va `LOGIN_KEY` (o'zingiz o'ylab topgan uzun maxfiy so'z).
3. Vercel → **Storage → Create Database → Upstash for Redis** (bepul) → loyihaga ulang. Kunlik raqamlar
   tarixi va Telegram ulanishi shu bazada saqlanadi. Keyin **Redeploy**.
4. Kompyuterda `/api/tglogin?key=<LOGIN_KEY>` ni oching va kanal admini akkaunti bilan QR kodni skanerlang:
   Telegram → Sozlamalar → Qurilmalar → **Qurilmani ulash**. Tayyor sessiya `tg:session` kalitiga yoziladi.

Baza bo'lmasa eski usul ham ishlaydi: `python -m telegram_analiz.make_session` bergan kalitni `TG_SESSION` ga
qo'yish. Bazadagi QR sessiyasi `TG_SESSION` dan ustun.

Telegram bitta sessiya kaliti bir vaqtda bir nechta serverdan ishlatilsa uni bekor qiladi. Shuning uchun
Telegram'ga faqat qulfni (`tg:<kanal>:admin_lock`, 90 soniya) olgan server nusxasi ulanadi, natija bazada
umumiy saqlanadi (`tg:<kanal>:admin_raw`) va qolgan nusxalar shuni ishlatadi. Statistika yangilanmay
qolsa (masalan, sessiya bekor qilingan bo'lsa), sahifa tepasida sariq ogohlantirish chiqadi; unda
yuqoridagi 4-qadamni takrorlang (qayta deploy kerak emas).

**Yopiq kanal.** Kanal yopiq bo'lsa (ochiq @username yo'q), `t.me/s/...` sahifasi ishlamaydi. Unda Vercel'ga
`TG_CHANNEL` = kanalning taklif havolasi (`https://t.me/+...`) qo'shing: sayt kanalni shu havola orqali topadi
(sessiya akkaunti kanalda admin/a'zo bo'lishi kerak) va postlarni (oxirgi 120 kun), kanal nomi va obunachilar
sonini ham admin sessiyasi orqali, statistika bilan bitta ulanishda oladi.

`LOGIN_KEY` li havola va sessiya akkauntingizga kirish kalitidir: hech kimga bermang. Bekor qilish: Telegram →
Sozlamalar → Qurilmalar → "Junior Telegram dashboard" → Tugatish.

### Oy boshidagi son o'zgarmaydi

Telegram eski kunlardagi jami obunachilar sonini keyinroq tuzatib turadi (masalan, o'chirilgan
akkauntlar). Shuning uchun har oyning boshidagi son birinchi hisoblanganda bazaga
(`tg:<kanal>:month_start:<YYYY-MM>`) bir marta yoziladi va keyin o'zgarmaydi; sof o'zgarish
"oy oxiri − qotirilgan oy boshi" bo'yicha hisoblanadi.

"Oy boshida" kartochkasi har doim ko'rinadi (sayt standart holatda **Shu oy** bilan ochiladi; boshqa davr
tanlansa, yonida alohida "Davr boshida" chiqadi). Kerak bo'lsa sonni `/api/plan` orqali (`{"action": "month_start", "month": "2026-11", "total": N}`)
qo'lda tuzatish mumkin; bo'sh `total` avtomatik hisobga qaytaradi.
### Yangi va eski auditoriya

"Qo'shildi" va "Chiqib ketdi" kartochkalari bosilsa, tafsilot alohida oynada (modal) ochiladi:

* **Qo'shilganlar:** birinchi marta qo'shilganlar / qaytganlar (oldin chiqib ketgan), va ulardan
  keyin chiqib ketganlar soni va foizi.
* **Chiqib ketganlar:** shu davrda qo'shilganlar (yangi auditoriya) / eski obunachilar (davrdan oldin
  qo'shilgan) / noma'lum.

Oynalarda sanali **kunlar bo'yicha jadval** ham bor (har kuni nechta qo'shilgan/chiqib ketgan; jami — Telegram
grafigidan, bo'linish — jurnaldan). Qo'shildi oynasida **"Qayerdan keldi"**: Telegram manbalari (havola,
o'xshash kanallar, qidiruv, ...) jami va kunlar bo'yicha, hamda jurnal bo'yicha **taklif havolalari** (reklama
uchun alohida nomli havola yaratilsa, qaysi reklama nechta obunachi keltirgani ko'rinadi).

Manba — kanalning "So'nggi harakatlar" (admin log) jurnali: kim qachon qo'shilgan va chiqqan.
Telegram uni faqat 48 soat saqlaydi, shuning uchun sayt jurnalni yig'ib, Upstash'da saqlab boradi
(`tg:<kanal>:members`; obunachi ID'lari faqat HMAC-xesh ko'rinishida, ism/username saqlanmaydi).
Sayt ochilmasa ham har kuni bir marta yig'ish uchun `vercel.json` da cron bor. Kuzatuv boshlanishidan
oldin qo'shilganlar "noma'lum" bo'ladi; to'liq ajratish kuzatuv boshlangan keyingi oydan.

### Postlar natijasi va post turlari

"Postlar natijasi" jadvali (`telegram_analiz/impact.py`) har post chiqqandan keyingi 24 soatda nechta odam kirgani va
chiqqanini (obunachilar jurnalidan) hamda postga nechta lid kelganini ko'rsatadi. Jurnal shu kunning kamida 85% harakatini
ko'rmagan bo'lsa, son o'rniga "—" chiqadi. Bu bog'liqlik, sabab isboti emas: reklama ham odam olib keladi.

Ochiq sahifa ayrim postlarning turini bermaydi. Ularning ID'si `tg:<kanal>:post_need` ga yoziladi, keyingi admin ulanishi
asl turi va matnini bir marta olib, `tg:<kanal>:post_media` ga saqlaydi (`telegram_analiz/post_media.py`).

### Nega obunachilar chiqib ketmoqda (Tavsiyalar bo'limi)

Telegram sababini aytmaydi, shuning uchun sayt bog'liqliklarni qidiradi va ularga mos tavsiya beradi:
odatdagidan ko'p chiqish bo'lgan kunlar va o'sha kungi postlar, sotuvga oid postlar (narx, chegirma,
"adminga yozing") va kuniga post soni bilan chiqishlar, yangi kelganlarning 2 kun ichida ketish ulushi,
post chiqqandan keyingi 3 soatdagi chiqishlar va eng ko'p chiqish soati. Bu isbot emas, nimani sinab
ko'rishni ko'rsatadi.

## Kunlik hisobot (Telegram bot)

Har kuni Toshkent vaqti bilan 09:00–09:59 orasida (Vercel Hobby cron aniq daqiqani kafolatlamaydi) bot kechagi kun
natijasini yuboradi: qo'shildi, chiqib ketdi, jami, postlar va ko'rishlar, oy boshidan natija va plan bajarilishi.

Sozlash: Vercel'da `CRON_SECRET` va `LOGIN_KEY` bo'lsin, keyin `/api/report?key=<LOGIN_KEY>` sahifasida
@BotFather'dan olingan bot tokenini kiriting va "Botni ochish" → **Start** ni bosing. Token va qabul qiluvchilar
Upstash'da (`tg:report_bot`) saqlanadi; hisobotni faqat shu maxfiy havola orqali Start bosganlar oladi.

### Jonli yangilanish

Hisobot boti kanalda admin bo'lsa, Telegram har bir kirish va chiqishni unga darhol yuboradi (`chat_member`). `api/bot.py`
uni `tg:<kanal>:door_feed` ga yozadi, ochiq sahifa 15 soniyada bir so'raydi. Yangi
harakat chiqsa, faqat animatsiya emas, raqam va grafiklar ham yangilanadi (`JR.need`, ko'pi bilan daqiqada bir marta). Telegram ba'zan bunday xabarni o'tkazib
yuboradi, shuning uchun asosiy manba 5 daqiqada bir o'qiladigan jurnal bo'lib qoladi.

* Webhook'ni yangilash va bot adminligini tekshirish: `/api/report?key=<LOGIN_KEY>&step=hook`.
* **Cloudflare (Workers Free, ixtiyoriy):** `cloudflare/worker.js` saytni Vercel'dan o'tkazib beradi va yangi harakat
  haqida ochiq sahifalarga WebSocket orqali darhol signal yuboradi. Har 5 daqiqada saytni
  o'zi ochib, ma'lumotni yangilatadi. Worker'da maxfiy kalit ham, ism ham yo'q.
  Yuklash: `cd cloudflare && npm install && npx wrangler deploy`, keyin Vercel'da `LIVE_URL` = Worker manzili va
  `step=hook` ni qayta ochish. Worker ishlamay qolsa, `LIVE_URL` ni o'chirib `step=hook` ni yana ochish kifoya.

### Lidlar, eshik sahnasi va grafiklar

* **Lidlar** (`telegram_analiz/leads.py`): post ostida "+" yoki "➕" yozgan odamlar Telegram'ning ochiq izohlar sahifasidan
  sanaladi (akkaunt sessiyasi ishlatilmaydi). Bir odam davrda bir marta, birinchi "+" kuni bo'yicha. Bazaga
  (`tg:<kanal>:leads`) faqat xesh, vaqt, izoh raqami va javob bor-yo'qligi yoziladi. Telegram ism bermagan yoki sahifa
  ochilmagan holatlar saytda aytiladi, 0 deb ko'rsatilmaydi.
* **Kim kirdi, kim chiqdi** (`telegram_analiz/door.py`, `scenes.py`, `api/door.py`): oxirgi 24 soat harakatlari uch
  sahnadan birida ko'rinadi: *Eshik*, *Daraxt* (oy boshidan sof o'sish, to'liq daraxt = +10%), *Xona* (harorat 65% kirish
  va chiqish, 35% 3–10 kunlik postlar ko'rilishining oldingi oyga nisbati; faslga qarab sovuq yoki issiq). Tanlov brauzerda eslab qolinadi. Sayt ochiq bo'lgani uchun ismlar faqat egasining brauzerida chiqadi: `/api/door?open=<door.names_token(LOGIN_KEY)>`
  bir marta ochiladi (`/api/door?close=1` yashiradi). Ismlar alohida kalitda 48 soat saqlanadi.
* **Yangilash** (`report.SOFT_SCRIPT`): sahifa qayta ochilmaydi, yangi HTML orqada olinib, faqat `<main>` almashadi.
* **Grafiklar** (`telegram_analiz/charts.py`): har birida "Chiziqli / Ustunli" tanlovi, kursor ostida qiymatlar.

## Plan bo'limi (sayt)

"Asosiy" va "Tavsiyalar" orasidagi **Plan** bo'limida har oy uchun maqsadlar kiritiladi va fakt bilan
solishtiriladi: fakt / plan, bajarilish foizi, bugungacha qayerda bo'lish kerakligi, holat
(Oldinda / Rejada / Orqada), farq, kuniga qancha kerak va oy oxiri prognozi.

* Avtomatik fakt: qo'shilgan / chiqib ketgan obunachilar, sof o'sish, oy oxiridagi obunachilar
  (admin statistikasi), postlar soni, ko'rishlar, o'rtacha ko'rish, reaksiyalar.
* Qo'lda: "Boshqa" ko'rsatkichlar (masalan, **Sifatli lidlar**) — plan va faktni o'zingiz yozasiz.
* Planlar Upstash bazasida saqlanadi (`/api/plan`), shuning uchun baza ulangan bo'lishi kerak.
* Sayt ochiq bo'lgani uchun Vercel'ga `PLAN_PASSWORD` qo'yishni tavsiya qilamiz: shunda planni faqat
  parolni bilgan kishi o'zgartiradi (ko'rish hammaga ochiq qoladi).

## Obunachilar: qo'shilgan, chiqib ketgan, oy boshi/oxiri (admin uchun, buyruq qatori)

Bu ma'lumot ochiq sahifada yo'q — faqat kanal adminlariga Telegram statistikasida ko'rinadi.
Shuning uchun o'z akkauntingiz bilan **o'z kompyuteringizda** ishga tushirasiz:

1. https://my.telegram.org → **API development tools** → `api_id` va `api_hash` oling.
2. Telethon o'rnatilgan bo'lsin (`pip install telethon`).
3. Ishga tushiring (birinchi marta telefon raqam va Telegram yuborgan kod so'raladi):

```bash
python -m telegram_analiz.admin_stats @junior_ITacademy --month 2026-10 --api-id 12345 --api-hash abcdef... --html obunachilar.html --save-json admin_stats.json
```

Natija: oy boshidagi va oxiridagi obunachilar, qo'shilganlar, chiqib ketganlar, sof o'zgarish,
chiqib ketish foizi, kunlik grafik va jadval. `--save-json` bilan saqlangan fayldan keyin
login qilmasdan boshqa oylarni ham ko'rish mumkin: `--from-json admin_stats.json --month 2026-09`.

* Akkauntingiz kanalda **admin** bo'lishi kerak.
* `telegram_analiz.session` fayli akkauntingizga kirish kalitidir — hech kimga bermang, GitHub'ga yuklamang
  (`.gitignore` da bor).
* Telegram statistikasi odatda oxirgi bir necha oyni qamraydi; eski oylar bo'lmasligi mumkin.

## 2. Chat eksportini tahlil qilish

Telegram Desktop → chat → ⋮ → **Export chat history** → Format: **Machine-readable JSON**.

```bash
python -m telegram_analiz ~/Downloads/Telegram\ Desktop/ChatExport_2026-11-02/result.json --html chat.html
```

To'liq akkaunt eksporti (Settings → Advanced → Export Telegram data) ham ishlaydi:

```bash
python -m telegram_analiz result.json --list
```

```bash
python -m telegram_analiz result.json --chat "Guruh nomi" --html guruh.html
```

## Natijalar

* **Konsol** — qisqa matnli hisobot
* `--html FAYL` — grafiklar bilan bitta faylli hisobot (oflayn ochiladi, qorong'i rejim bor)
* `--json FAYL` — barcha raqamlar, boshqa vositalarda ishlatish uchun

## Testlar

```bash
python -m unittest discover -s tests -v
```

## Loyiha tuzilishi

```
telegram_analiz/
  loader.py    — result.json o'qish (oddiy va to'liq eksport)
  scraper.py   — t.me/s/<kanal> sahifalaridan postlarni yig'ish
  analyzer.py  — statistika va tavsiyalar
  report.py    — konsol / HTML / JSON hisobot
  cli.py       — buyruq qatori
tests/         — testlar va sun'iy namunaviy ma'lumotlar
```

# قسم Member 2 — GUI Design وSystem Integration

**العضو:** اندرو (Andrew) — GUI Developer.

## الهدف ودور الواجهة

نفذت واجهة Pygame للـ Rubik's 2×2 Cube عشان المستخدم يقدر يلعب بالحركات الحقيقية، يختار Search Algorithm، يطلب Hint، ويتابع الحل خطوة بخطوة. الواجهة بتوضح حالة الكيوب ونتيجة البحث ووقت اللاعب وعدد حركاته، ومعاها Top 5 Leaderboard ووضع Time-Attack. محرك الكيوب وخوارزميات البحث بتفضل في ملفاتها الأصلية؛ الواجهة بتستخدم الـ Shared API عشان توصل شغل الفريق ببعضه.

## GUI Design

التصميم عبارة عن نافذة ثابتة المقاس `1200 × 960`، فيها Cube Arena بتعرض 2D Net للأوجه الستة، وبجانبها Cards للتحكم والـ Telemetry والنتايج. الأوجه ظاهرة بالترتيب `U` فوق، و`L F R B` في صف الوسط، و`D` تحت. كل وش عليه Label، وكل Sticker مرسوم بلونه وحدوده؛ الأبيض كمان ليه Outline عشان يفضل واضح على الخلفية الفاتحة.

الـ Controls بتوضح الأزرار المتاحة والـ Disabled States. فيه Hover Feedback، ورسائل لحالة البحث أو الخطأ أو الحل، وMove Journal للحركات اليدوية. أثناء Playback بيظهر Solution Sequence مع تمييز الخطوة الحالية والتقدم. النصوص الطويلة بتتحدد بعرض البطاقة، وقايمة الحركات المعروضة بتتحرك كنافذة محدودة على المسار الكامل؛ كده البيانات الطويلة ما بتخرجش من مكانها. التصميم مبني على Fixed Cards، ومش بيقدم Layout بيتغير تلقائياً مع أي حجم شاشة.

## GUI Architecture وحساب إحداثيات الـ 2D Net

تدفق الواجهة هو `Input → perform_action → Session State → update → Rendering`. الـ Input بيحوّل ضغطات الكيبورد والماوس إلى Actions؛ حالة الجلسة بتحتفظ بالكيوب والـ History والتوقيت وحالة البحث والـ Playback. `update` بتتابع الـ Future ومواعيد الحركات والـ Deadline، والرسم بيعرض الحالة الحالية. محرك الكيوب هو مصدر الحقيقة للحركات؛ الرسم بياخد ألوانه من `get_facelets(state)` بدل الاحتفاظ بنسخة ألوان منفصلة عن الحالة المنطقية. الـ Worker بيرجع نتيجة للـ Main Thread، والـ Main Thread وحده هو اللي بيعدّل حالة الواجهة ويرسمها.

ترتيب البيانات `FACE_ORDER = U, R, F, D, L, B` مختلف عن ترتيب الأوجه على الشاشة. لو رقم الوش في ترتيب البيانات هو `k`، ورقم Sticker جوّه الوش هو `j` من 0 إلى 3، يبقى:

```text
facelet_index = 4*k + j
row = j // 2
column = j % 2
x = face_x + column * tile_pitch
y = face_y + row * tile_pitch
```

`(face_x, face_y)` هي نقطة بداية الوش في الـ Net، ومكان كل وش بيتحدد من خريطة `FACE_POSITION` وإزاحة منطقة الرسم. `tile_pitch` هي المسافة بين بدايات المربعات المتجاورة؛ ولو فيه Gap أو Inset بيتطبق على مستطيل اللون جوّه الخلية. مثال: للوش `F`، `k = 2`، فالـ Sticker الأخير `j = 3` بيتقري من Index 11 وبيترسم في الصف 1 والعمود 1، أي أسفل يمين الوش. كده اختيار اللون من ترتيب البيانات مستقل عن اختيار مكان عرضه على الشاشة.

## Input والـ Shared Actions

| التحكم | النتيجة |
|---|---|
| `U` / `R` / `F` | Clockwise Quarter Turn للوش المطلوب |
| `Shift` مع حرف الوش | Inverse Turn، زي `R'` |
| `1` / `2` / `3` | `U2` / `R2` / `F2` |
| `Alt` مع حرف الوش | Half Turn؛ Alt ليه الأولوية لو Shift مضغوط كمان |
| `Space` | Scramble جديد ومسح History الجولة السابقة |
| `Esc` | Reset للكيوب والجولة وإيقاف Playback وتجاهل أي Search Result قديم |
| `Enter` | Solve بالخوارزمية المختارة |
| `H` | Hint باستخدام IDA* لو موجودة، وإلا الخوارزمية المختارة |
| `Ctrl+Z` / `Ctrl+Y` | Undo / Redo |
| `P` | Pause / Resume للـ Playback |
| `T` | تغيير وضع Normal / Time-Attack، مع Reset للجولة |
| Left Mouse Click | تنفيذ زرار أو تغيير الخوارزمية من الـ Controls |

الـ Keyboard والـ Mouse بيوصلوا لنفس `perform_action`، فشروط التفعيل وسلوك الزرار ما بيتكرروش في أكتر من مكان. الـ Rectangles المستخدمة لرسم الأزرار هي نفسها المستخدمة في Hit Testing. Right Click وخارج الأزرار ما بينفذوش Action. الـ Modifier Keys بتتقري من `event.mod` وقت وصول الحدث، والـ Key Repeat بيتتجاهل عشان ضغطة طويلة ما تتحولش لحركات غير مقصودة. Ctrl وMeta محجوزين للاختصارات وبيمنعوا تنفيذ Face Turn بالخطأ.

## System Integration

| جزء المشروع | استخدامه من الواجهة |
|---|---|
| `src.cube.SOLVED` و`is_solved(state)` | البداية، Reset، والتحقق من الفوز |
| `apply(state, move)` و`inv(move)` | الحركات اليدوية وPlayback وUndo/Redo |
| `scramble(n)` | إنشاء جولة جديدة بحالة حقيقية |
| `get_facelets(state)` و`FACE_ORDER` | تحويل الحالة إلى 24 Sticker للرسم |
| `src.solvers.SOLVERS` | أسماء الخوارزميات والدالة المرتبطة بكل اسم |
| `solve(state) -> (moves, nodes)` | عقد موحد لطلب الحل وقراءة الإحصائيات |
| `Leaderboard.add_score(name, seconds)` و`top()` | عقد حفظ وعرض أفضل النتائج، مع GUI-local Fallback عند الحاجة |

قائمة الخوارزميات بتتبني من `SOLVERS` وقت الاستخدام. الاختيار الافتراضي IDA* لو موجودة، وإلا أول اسم في الـ Registry. إضافة اسم جديد مش محتاجة كتابة قائمة ثابتة جديدة في الواجهة. الـ Hint بيستخدم أول حركة فقط من مسار كامل تم التحقق منه؛ ده يدي خطوة صحيحة من غير تشغيل الحل كله.

الواجهة بتحافظ على Helpers العامة زي `draw_cube` و`FACE_POSITION` و`KEY_TO_MOVE`، وعلى شكل الـ Cube State والعقد المشترك. تنفيذ خوارزميات Member 1 وGreedy وملفات Benchmark وGame Features ما بيتغيرش ضمن شغل GUI.

## Background Search من غير تعطيل الـ Event Loop

لما المستخدم يضغط Solve أو Hint، الواجهة بتاخد Snapshot من الحالة الـ Immutable وتبدأ Daemon Thread لتشغيل الـ Solver. الـ Thread بيتعامل مع البحث فقط، ومش بينادي أي Pygame Rendering. النتيجة أو الـ Exception بيتحطوا في `Future`؛ الـ Main Thread بيعمل Poll في `update` من غير انتظار Blocking أو `join`.

قبل قبول النتيجة، الـ Worker بيتأكد من نوع المسار وعدد الـ Nodes وأسماء الحركات، وبعدها بيعمل Replay لكل الحركات من نفس الـ Snapshot ولازم يوصل إلى `SOLVED`. مسار ناقص أو حركة مجهولة أو Solver فشل بيتحول لرسالة خطأ واضحة، والكيوب والـ History بيفضلوا زي ما كانوا. وجود Greedy في الـ Registry مش معناه إن Stub Result بيتقبل تلقائياً؛ نفس Validation بيتطبق عليه.

Stop أو Reset أو إغلاق النافذة بيعملوا Discard لنتيجة البحث. الـ Thread الجاري مش بيتقتل لأن الـ Solver API الحالي مفيهوش Cooperative Cancellation. النتيجة المتأخرة ما بتتطبقش على جولة جديدة، وما بيتفتحش Search Worker تاني لنفس الـ Session قبل انتهاء القديم. المستخدم يقدر يرجع للتحكم اليدوي، لكن البحث الملغي ممكن يفضل يستهلك CPU لحد ما يخلص.

الـ Main Loop بيستهدف حد أقصى 60 Frame في الثانية. الـ Background Thread بيمنع انتظار الـ Solver مباشرة في الـ Event Loop، لكنه مش وعد بثبات 60 FPS: CPU Load وPython GIL ممكن يأثروا على سلاسة الرسم، خصوصاً مع BFS على حالات عميقة.

## Playback والـ Telemetry

بعد اكتمال الحل، الحركات بتدخل Queue وتتطبق على الحالة الأصلية بالتتابع. التوقيت مبني على Pygame Ticks بدل `sleep`: السرعة العادية بفاصل 450 ms، والسرعة المضاعفة 225 ms. كل Frame بيطبق على الأكثر حركة واحدة مستحقة. Pause بيوقف التقدم، وResume بيبدأ فاصل جديد، وStop بيوقف بقية المسار مع الاحتفاظ بالحركات اللي اتطبقت فعلاً. الحركات دي بتدخل History، فينفع Undo/Redo بعد انتهاء التشغيل أو إيقافه.

الـ Solver Telemetry بتعرض اسم الخوارزمية والوقت بالـ Milliseconds وعدد الـ Nodes زي ما رجع من الخوارزمية. الوقت المقاس خاص بنداء البحث، ومش مدة عرض الـ Animation. أول IDA* Call ممكن يشمل بناء الـ Pattern Databases لو لسه مش Cached. تعريف Nodes مختلف بين BFS وBi-BFS وIDA*؛ عرض العدد في الواجهة مش بديل عن شروط المقارنة العادلة في Benchmark.

عداد حركة اللاعب وPlayer Timer منفصلين عن Solver Statistics. العداد بيمثل الحركات البشرية الموجودة حالياً في الـ History: Undo لحركة بشرية ينقصه وRedo يرجعه، لكن حركات AI ما تزودهوش حتى لو اتعملها Undo/Redo. ده مش عداد إجمالي ضغطات المستخدم من بداية الجلسة.

التايمر العادي بيبدأ مع أول Action يدوي فعلي بعد الـ Scramble، بما فيه Undo/Redo المتاحين. بيتوقف عند الحل أو طلب Solve/Hint، ووقت البحث والـ AI Playback مش بيتحسب كوقت لعب يدوي. بعد Stop أو فشل البحث، التايمر بيكمل فقط مع أول Action يدوي جديد؛ مجرد انتهاء الـ Worker ما يشغلوش تلقائياً. Scramble وReset بيبدأوا جولة نظيفة؛ تغيير سرعة Playback ما بيغيرش زمن البحث المسجل.

## Undo/Redo والـ Local Adapters

`src/game/features.py` لسه Scaffold تابع لـ Member 3، فواجهة اللعب بتستخدم GUI-local Adapters للوظائف اللازمة. الـ History بيحتفظ بقائمتين `done` و`undone`، ومعاهم Provenance بيحدد مصدر كل حركة: لاعب أو AI. Undo بياخد آخر حركة ويرجع عكسها باستخدام `inv`، وRedo بيرجع الحركة الأصلية بنفس المصدر. أي حركة جديدة بعد Undo بتمسح فرع الـ Redo، وكل Session ليها قوائم مستقلة. Scramble وReset بيمسحوا القوائم كلها.

الـ `_LeaderboardStore` هو Fallback محلي فعلي بيطبق نفس عقد `add_score` و`top`، لأن Leaderboard المشترك لسه Stub؛ الواجهة مش بتعرض الـ Demo Rows الثابتة بتاعته. بيقرأ من `data/leaderboard.txt`، والكتابة القياسية بصيغة CSV: `name,seconds`. القراءة بتقبل كمان Tab وSemicolon واسم متبوع بالوقت كآخر جزء مفصول بمسافة. السطور المشوهة والأسماء الفاضية والأوقات السالبة أو `NaN` أو `Infinity` بتتجاهل، والعرض بيقتصر على أسرع خمس نتائج صالحة.

القراءة ما بتكتبش في الملف. وقت الحفظ بيتكتب ملف مؤقت في نفس المجلد وبعدها `os.replace` بيستبدل الملف بشكل Atomic؛ لو الكتابة فشلت بتفضل البيانات القديمة محفوظة ويتنظف الملف المؤقت. غياب الملف بيظهر Empty State؛ خطأ قراءة أو كتابة بيتعرض كـ Notice من غير ما يوقع اللعبة، والملف اللي ما اتقراش ما بيتكتبش فوقه. اسم الحفظ الحالي ثابت `Player`، ومفيش Name Entry Field. الوضع العادي وTime-Attack بيشتركوا في نفس Top 5، والواجهة بتوضح ده.

النتيجة بتتسجل مرة واحدة فقط لجولة بدأت بـ Scramble واتحلت يدوياً من غير طلب Solve أو Hint. مجرد طلب AI بيخلي الجولة Assisted حتى لو اتعمل Stop قبل ما ترجع أي حركة؛ لازم Scramble جديد لجولة Ranked. التحقق من اكتمال الجولة منفصل عن مجرد رسم كيوب محلول، عشان تكرار `update` أو Undo/Redo ما يعملش Score مكرر. الجولة بتتقفل بعد أول إنهاء حتى لو حفظ النتيجة فشل؛ محاولة Undo/Redo بعد كده في الوضع العادي ما تعيدش تسجيل الوقت. لو Scramble عشوائي رجع `SOLVED` نادراً، بتتطبق R إضافية عشان الجولة ما تبدأش محلولة.

## Time-Attack

مراحل الجولة ممكن تتوصف كـ State Machine؛ الأسماء هنا وصف لسلوك الواجهة:

| الحالة | الحدث | النتيجة |
|---|---|---|
| Ready | Scramble | Active؛ تسجيل بداية التحدي وDeadline بعد 60 ثانية |
| Active | حل الكيوب قبل Deadline | Won؛ إيقاف الجولة وحفظ النتيجة المؤهلة مرة واحدة |
| Active | الوقت الحالي وصل Deadline أو عدّاه | Timed Out؛ إنهاء الجولة وقفل تعديل الكيوب |
| Won أو Timed Out | Scramble | Active بجولة جديدة |
| أي حالة | Reset أو تغيير Mode | إنهاء الجولة والرجوع للبداية |

زرار Mode أو `T` بيبدل بين Normal وTime-Attack مع Reset؛ بعد اختيار Time-Attack بنضغط Scramble عشان يبدأ Countdown مدته 60 ثانية. طول ما وضع Time-Attack مختار، Solve وHint بيبقوا Disabled. الفوز محتاج الوصول للحل قبل الـ Deadline؛ عند مرور `60,000 ms` بالضبط بتتحسب Timeout قبل تنفيذ أي حركة وصلت في نفس اللحظة. التحقق بيحصل في `update` وقبل تنفيذ Actions والـ Keyboard Input، فالتأخر في Frame ما يديش حركة زيادة بعد الموعد. Pause بتاع Playback ما بيوقفش Countdown التحدي.

وقت التحدي والـ Score بتاعه بيتحسبوا من بداية الـ Scramble، بينما Player Timer العادي بيبدأ من أول Action يدوي. التفريق ده بيخلي قاعدة الستين ثانية واضحة، وفي نفس الوقت وقت حل اللاعب في الوضع العادي ما يشملش مدة التفكير قبل أول حركة. بعد Win أو Timeout التعديل اليدوي وUndo/Redo بيتقفلوا لحد Scramble جديد أو Reset أو تغيير Mode. تغيير Mode بيتجاهل أي نتيجة AI قديمة، وReset ينهي الجولة الحالية ويعيد الحالة للبداية.

## How to Run

الأوامر بتتكتب من جذر المشروع باستخدام Python 3.10 أو أحدث:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m src.gui.main
```

لو الـ Virtual Environment موجودة بالفعل، نستخدم آخر أمرين بس حسب الحاجة. Pygame مطلوب لفتح الواجهة؛ محرك الكيوب وخوارزميات Member 1 بيعتمدوا على Python Standard Library.

سيناريو عرض سريع: نفتح الواجهة، نعمل Scramble، نجرب R وShift+R وUndo/Redo، نختار الخوارزمية، ونضغط Solve. نتابع الحركات والإحصائيات، ونجرب Pause وSpeed وStop. لجولة Score صالحة، نبدأ Scramble جديد ونحل يدوياً من غير مساعدة. نقدر بعد كده نجرب Time-Attack ونتابع Countdown ونتيجة الفوز أو Timeout.

## Verification

تشغيل الاختبارات من جذر المشروع:

```powershell
.venv\Scripts\python -m unittest discover -s tests
```

نتيجة التأكيد النهائي من تشغيل الأمر مرة واحدة: `Ran 59 tests in 16.259s`، ثم `OK (skipped=1)`، وExit Code يساوي `0`. الاختبار المتخطي محسوب ضمن الـ 59؛ نتيجة التشغيل ناجحة مع Skip واحد.

اختبارات GUI بتستورد Pygame بشكل Lazy وبتتعملها Skip لو المكتبة مش موجودة، عشان اختبارات محرك الكيوب تفضل مستقلة. الاختبارات بتتحقق من كل الحركات التسع والـ Modifier Precedence، وUndo/Redo وSession Isolation، وربط الأزرار وحالات التعطيل، واختيار الخوارزمية من Registry متغير.

البحث والـ Playback بيتختبروا باستخدام Futures وتوقيت محدد بدل انتظار زمني عشوائي. اختبار Worker حقيقي باستخدام Events بيتأكد إن Reset يشتغل قبل انتهاء البحث، وإن النتيجة القديمة ما تغيرش الكيوب. فيه تغطية لـ Hint بحركة واحدة، والـ Pause/Resume/Speed/Stop، وValidation للنتايج الخاطئة والـ Exceptions. اختبارات الجولة والتوقيت والحفظ بتستخدم وقت وملفات مؤقتة بدل تعديل بيانات اللاعبين الفعلية.

فحص الرسم لازم يشمل حالات Solved وScrambled وSearching وPlaying وPaused وError، ومعاها Leaderboard وTime-Attack Win/Timeout. الـ Visual Review بيكمل الاختبارات المنطقية عشان يتأكد من وضوح الألوان والنصوص، وعدم خروج البيانات من البطاقات، وتطابق مكان الرسم مع Click Targets.

## حدود التنفيذ

- العرض 2D Net مع تحديثات متتابعة للحركات، ومفيش 3D Rotation أو Tween Animation للوش نفسه.
- النافذة بتستخدم Layout ثابت؛ مش Responsive Layout لكل المقاسات.
- Stop بيمنع استخدام نتيجة البحث ومش بيوقف CPU Work داخل Solver شغال.
- جودة وأمثلية الحل مسؤولية الخوارزمية؛ الواجهة بتتحقق من إنه بيحل الحالة فعلاً، ومش بتثبت الأمثلية بنفسها.
- الـ Leaderboard محلي باسم `Player`، ومش فيه Accounts أو Online Ranking أو فصل ملفات ترتيب الوضعين.
- استبدال الـ GUI-local Adapters بتنفيذ Member 3 النهائي محتاج الالتزام بنفس API وقواعد الجولة والحفظ.

مساهمة Member 2 بتغطي GUI Design وInput وRendering وAsync Search Integration وPlayback وبيانات الجولة، مع الحفاظ على مسؤوليات خوارزميات البحث وGame Features المشتركة.

/* Slot Lock i18n — 中文 / English / Русский
 * 语言优先级：浏览器 localStorage（本机显式选择）
 *           > config.json 的 lang（跨浏览器/机器的显式选择）
 *           > 浏览器语言嗅探 > english
 */
"use strict";

const I18N = {
  zh: {
    joiner: "，",
    doc_title: "插槽控制器 · Slot Lock",
    app_title: "插槽控制器",
    app_sub: "双路 CPU · 引擎插槽锁定 · 每秒重钉",
    admin: "管理员", user: "普通权限",
    admin_title: "以管理员身份运行可确保对一切进程钉核",
    monitoring: "监控中", hb_title: "监控心跳", lang_title: "界面语言",
    offline: "与后端失联 —— 请以管理员身份重新运行 SlotLock",
    swap: "一键对调",
    swap_title: "一键调换两个引擎的 CPU 分配（立即生效）",
    interval: "重钉间隔", sec: "{n} 秒",
    apply_existing: "对软件启动前已在运行的进程也自动钉核",
    gpu_invert: "GPU 侧判定反了（实测优先）",
    gpu_invert_title: "GPU↔CPU 侧的对应关系基于 PCIe 总线窗口↔NUMA 升序的固件惯例，本机没有权威接口可查证。若把引擎换到另一侧并重启后再测，速度反而更好，就打开此开关——实测优先于推断，所有 GPU 建议立即对调",
    setnote_notadmin: "提示：非管理员运行时，对高完整性进程钉核可能被拒绝",
    events: "事件流",
    footer_html: "原理：线程组亲和 <code>SetThreadGroupAffinity</code> 跨处理器组移动线程 —— " +
      "任务管理器与 llama.cpp 内置 <code>--cpu-mask</code> 均受 64 核单组限制，无法在本机（72 核双组）工作。",
    st_idle: "待启动", st_watching: "已发现 · 未钉核", st_pinned: "已锁定",
    st_error: "钉核异常", st_disabled: "已停用", st_paused: "总闸关闭",
    lock_master: "钉核总闸",
    lock_title: "钉核总闸：关闭后一切钉核立即暂停（含手动应用），是引擎启动异常时的逃生开关",
    paused_bar: "钉核总闸已关闭 —— 引擎不再被钉核（手动“立即应用”同样被拦下）。" +
      "拨回开关或运行 <code>SlotLock.exe --resume</code> 恢复。",
    grace: "启动宽限", ms: "毫秒",
    grace_title: "引擎新进程出现后延迟多久再钉核；个别引擎启动期对亲和敏感时调大",
    gpu_ok: "GPU 与引擎同侧（CPU{cpu}）✓",
    gpu_warn: "GPU 在 CPU{suggest} 侧，引擎却在 CPU{current} —— 跨插槽走交换总线，降速源头",
    gpu_span: "GPU 横跨两颗 CPU（{gpus}）—— 部分流量必走交换总线，请把模型收拢到同一侧",
    gpu_adopt: "采纳建议",
    gpu_sub: "按 GPU 的 PCIe root complex 总线窗口推断 NUMA 侧（x86 惯例：窗口按插槽顺序分配）",
    mode_all: "全核",
    cpu_all: "CPU 全核",
    mode_all_title: "全核模式：线程轮转分布到两颗 CPU（每秒重钉）。追求单机吞吐/并发时打开；GPU 流量将按线程落位穿插槽总线。点回 CPU0/CPU1 即恢复钉侧",
    gpu_dual: "全核模式：线程分布于双 CPU，跨插槽流量是有意取舍",
    mode_badge_d: "全核",
    mode_d_title: "全核布位：线程轮转跨处理器组，每秒重钉新线程",
    mode_flat: "平铺",
    mode_flat_title: "平铺模式：钉在当前侧，但每个线程独占一颗物理核（先主后兄），消灭超线程兄弟争用——少线程重负载（CPU 专家池）常有增益。首次开启自动标定兄弟核（约 1 秒，正负对照抗噪）；标定不过自动降级为普通钉侧并稍后重试",
    mode_badge_f: "平铺",
    mode_f_title: "平铺布位：同侧每物理核一工人，独占执行单元与 L1/L2，每秒重钉",
    mode_flat2: "双U平铺",
    mode_flat2_title: "双U平铺：跨两颗 CPU，一人一颗物理核（两侧主核交错发号，用满再上兄弟核）——双侧内存带宽 + 零 SMT 争用的组合档。收益取决于模型页是否真的落在两侧内存，值得亲手 A/B",
    flat_calib_fail: "兄弟核标定未通过（负载噪声？），平铺暂按普通钉侧执行，稍后自动重试",
    card_lock: "持续锁定", apply_now: "立即应用",
    threads: "线程 <b>{ok}</b>/<b>{total}</b> 已钉入 CPU{cpu}",
    no_pid: "未运行 · 启动后自动接管", pending: "待钉核",
    mode_badge_p: "P定", mode_badge_t: "T线",
    mode_p_title: "进程已定组（最强，新线程自动继承）",
    mode_t_title: "线程级每秒重钉（效果等效）",
    sock_cpu: "物理 CPU {cpu}",
    sock_meta: "NUMA{cpu} · 处理器组{group} · {cpus} 核 · {mask}",
    // ---- 事件流（服务端 key）----
    watch_err: "监控异常：{err}",
    pid_fatal: "[{label}] pid {pid} 无法打开：{err}",
    move_reject_hard: "[{label}] pid {pid} 进程定组被拒（{err}）且线程钉核大面积失败",
    move_reject_fallback: "[{label}] pid {pid} 进程拒绝定组（线程横跨处理器组，Win32 限制）" +
      " —— 已自动切换为线程级每秒重钉，效果等效",
    pin_partial_fail: "[{label}] pid {pid} 钉核 {ok}/{total}，失败：{codes}",
    drift_fixed: "[{label}] pid {pid} 纠正漂移 {drift} 线程 → CPU{cpu}",
    pinned_new: "[{label}] 检测到新进程 pid {pid}，已钉 {ok}/{total} 线程 → CPU{cpu}",
    pid_exited: "[{label}] pid {pid} 已退出",
    pid_preexist: "[{label}] 发现先于本软件运行的 pid {pid}，默认不接管（可在设置开启或点“立即应用”）",
    swap_done: "一键对调：{plan}",
    assigned: "{label} 分配 → CPU{cpu}",
    engine_lock_on: "{label} 持续锁定已开启",
    engine_lock_off: "{label} 持续锁定已关闭",
    apply_existing_on: "已开启对已运行进程自动钉核",
    apply_existing_off: "已关闭对已运行进程自动钉核",
    gpu_invert_on: "已反转 GPU↔CPU 侧判定（以实测为准）",
    gpu_invert_off: "已恢复 GPU↔CPU 侧默认判定",
    lock_on: "钉核总闸已开启 —— 恢复每 tick 重钉",
    lock_off: "钉核总闸已关闭 —— 一切钉核暂停（引擎启动失败时可用作逃生开关，CLI：SlotLock.exe --resume 恢复）",
    engine_mode_dual: "{label} 切换为全核模式（线程分布到两颗 CPU）",
    engine_mode_single: "{label} 恢复钉侧模式（按所选 CPU 单侧钉核）",
    engine_mode_flat: "{label} 切换为平铺模式（每物理核一工人，同侧）",
    engine_mode_flatdual: "{label} 切换为双U平铺（跨两颗 CPU，每物理核一工人）",
    srv_shutdown: "收到关闭指令，服务器退出",
    dbg_ok: "SeDebugPrivilege 已启用（可接管服务/SYSTEM 级进程）",
    dbg_no: "SeDebugPrivilege 不可用",
    boot_admin: "插槽控制器启动（管理员模式）",
    boot_user: "插槽控制器启动（普通权限模式）",
    warn_notadmin: "当前非管理员运行：对以管理员启动的进程钉核可能被拒绝",
    engine_init: "{label} 初始分配 CPU{cpu}，监听 {exes}",
    // ---- Win32 错误码 ----
    err_5: "拒绝访问（请以管理员运行，或目标完整性更高）",
    err_6: "句柄无效",
    err_87: "参数错误",
    err_122: "进程横跨多组（正常，逐线程处理）",
    err_193: "目标进程无效",
    err_generic: "Win32 错误 {code}",
  },

  en: {
    joiner: ", ",
    doc_title: "Slot Lock — CPU slot locker",
    app_title: "Slot Lock",
    app_sub: "Dual-socket CPUs · pin each engine to one socket · re-pinned every second",
    admin: "Administrator", user: "Standard user",
    admin_title: "Running as Administrator guarantees pinning of every process",
    monitoring: "Watching", hb_title: "Watcher heartbeat", lang_title: "Interface language",
    offline: "Lost contact with the backend — run SlotLock again as administrator",
    swap: "SWAP",
    swap_title: "Swap both engines' CPU assignment (instant)",
    interval: "Re-pin interval", sec: "{n} s",
    apply_existing: "Also pin processes that were already running before the app started",
    gpu_invert: "GPU-side mapping is inverted (trust your benchmark)",
    gpu_invert_title: "The GPU↔CPU side mapping follows the firmware convention (PCIe window base ascending ↔ NUMA node ascending); this machine exposes no authoritative API to verify it. If moving an engine to the other side and restarting it measures faster, switch this on — measurement beats inference, and every GPU hint flips at once",
    setnote_notadmin: "Note: without administrator rights, pinning high-integrity processes may be denied",
    events: "Event stream",
    footer_html: "How it works: <code>SetThreadGroupAffinity</code> moves threads across processor groups — " +
      "Task Manager and llama.cpp's <code>--cpu-mask</code> are limited to a single 64-core group " +
      "and fail on this machine (72 cores, 2 groups).",
    st_idle: "Idle", st_watching: "Found · not pinned", st_pinned: "Pinned",
    st_error: "Pinning error", st_disabled: "Disabled", st_paused: "Master switch OFF",
    lock_master: "Master lock",
    lock_title: "Master switch: off pauses ALL pinning instantly (manual Apply too) — the escape hatch when an engine refuses to start",
    paused_bar: "Master lock is OFF — no engine is being pinned (manual “Apply now” is blocked too). " +
      "Flip the switch back or run <code>SlotLock.exe --resume</code>.",
    grace: "Startup grace", ms: "ms",
    grace_title: "Delay before pinning a freshly seen engine process; raise it if an engine is sensitive to affinity during startup",
    gpu_ok: "GPU on the engine's side (CPU{cpu}) ✓",
    gpu_warn: "GPU is on CPU{suggest} but the engine is pinned to CPU{current} — cross-socket bus traffic slows everything",
    gpu_span: "GPUs span both CPUs ({gpus}) — some traffic must cross the inter-socket bus; consolidate onto one side",
    gpu_adopt: "Adopt",
    gpu_sub: "GPU's NUMA side inferred from its PCIe root complex bus window (x86 convention: windows assigned in socket order)",
    mode_all: "ALL",
    cpu_all: "all cores",
    mode_all_title: "All-cores mode: threads rotate across both CPUs (re-pinned every second). Turn on for max single-engine throughput; GPU traffic will cross the socket bus by design. Click CPU0/CPU1 to pin back to one side",
    gpu_dual: "All-cores mode: threads span both CPUs — cross-socket traffic is the deliberate trade-off",
    mode_badge_d: "all",
    mode_d_title: "All-cores placement: threads rotate across processor groups, new threads re-pinned every second",
    mode_flat: "FLAT",
    mode_flat_title: "Flat mode: pinned to the chosen side, but every thread gets its own physical core (primary first, sibling later) — kills SMT sibling contention; big win for few-thread heavy pools (CPU expert pools). Siblings are auto-calibrated on first enable (~1 s, noise-proof with negative controls); on failure it degrades to plain pinning and retries later",
    mode_badge_f: "flat",
    mode_f_title: "Flat placement: one worker per physical core on the pinned side, exclusive execution units and L1/L2, re-pinned every second",
    mode_flat2: "FLAT×2",
    mode_flat2_title: "Dual-socket flat: spread across both CPUs, one worker per physical core (primaries alternate sockets, siblings only after all 36 cores are handed out) — both sockets' memory bandwidth plus zero SMT contention. Payoff depends on whether model pages actually live on both nodes; worth an A/B by hand",
    flat_calib_fail: "Sibling-core calibration failed (system load noise?) — flat mode runs as plain pinning for now, retry scheduled",
    card_lock: "Auto-lock", apply_now: "Apply now",
    threads: "Threads <b>{ok}</b>/<b>{total}</b> pinned to CPU{cpu}",
    no_pid: "Not running — auto-pins on start", pending: "pending",
    mode_badge_p: "P", mode_badge_t: "T",
    mode_p_title: "Process confined to the group (strongest; new threads inherit it)",
    mode_t_title: "Per-thread re-pin every second (equivalent effect)",
    sock_cpu: "Physical CPU {cpu}",
    sock_meta: "NUMA{cpu} · group {group} · {cpus} cores · {mask}",
    watch_err: "Watcher error: {err}",
    pid_fatal: "[{label}] pid {pid} could not be opened: {err}",
    move_reject_hard: "[{label}] pid {pid}: process group move denied ({err}) and most thread pins failed",
    move_reject_fallback: "[{label}] pid {pid}: process refused the group move (threads span processor groups, Win32 limit)" +
      " — switched automatically to per-thread re-pinning every second, equivalent effect",
    pin_partial_fail: "[{label}] pid {pid} pinned {ok}/{total}, failures: {codes}",
    drift_fixed: "[{label}] pid {pid}: corrected drift of {drift} threads → CPU{cpu}",
    pinned_new: "[{label}] new process pid {pid}, pinned {ok}/{total} threads → CPU{cpu}",
    pid_exited: "[{label}] pid {pid} exited",
    pid_preexist: "[{label}] found pid {pid} running before this app — not taken over by default" +
      " (enable in settings or press \"Apply now\")",
    swap_done: "Swap: {plan}",
    assigned: "{label} assigned → CPU{cpu}",
    engine_lock_on: "{label}: auto-lock enabled",
    engine_lock_off: "{label}: auto-lock disabled",
    apply_existing_on: "Auto-pinning of pre-existing processes enabled",
    apply_existing_off: "Auto-pinning of pre-existing processes disabled",
    gpu_invert_on: "GPU↔CPU side mapping inverted (benchmark wins)",
    gpu_invert_off: "GPU↔CPU side mapping restored to default",
    lock_on: "Master lock enabled — re-pinning resumed every tick",
    lock_off: "Master lock disabled — all pinning paused (escape hatch for engines that fail to start; restore: SlotLock.exe --resume)",
    engine_mode_dual: "{label} switched to all-cores mode (threads spread across both CPUs)",
    engine_mode_single: "{label} back to single-side pinning",
    engine_mode_flat: "{label} switched to flat mode (one worker per physical core, same side)",
    engine_mode_flatdual: "{label} switched to dual-socket flat (both CPUs, one worker per physical core)",
    srv_shutdown: "Shutdown command received — server exiting",
    dbg_ok: "SeDebugPrivilege enabled (services / SYSTEM processes can be taken over)",
    dbg_no: "SeDebugPrivilege unavailable",
    boot_admin: "Slot Lock started (administrator mode)",
    boot_user: "Slot Lock started (standard user mode)",
    warn_notadmin: "Not running as administrator: pinning elevated processes may be denied",
    engine_init: "{label} initially assigned CPU{cpu}, watching {exes}",
    err_5: "Access denied (run as administrator, or target integrity is higher)",
    err_6: "Invalid handle",
    err_87: "Invalid parameter",
    err_122: "Process spans multiple groups (normal, handled per thread)",
    err_193: "Invalid target process",
    err_generic: "Win32 error {code}",
  },

  ru: {
    joiner: ", ",
    doc_title: "Slot Lock — фиксатор слотов CPU",
    app_title: "Фиксатор слотов",
    app_sub: "Двухсокетные CPU · каждый движок в свой слот · закрепление каждую секунду",
    admin: "Администратор", user: "Обычные права",
    admin_title: "Запуск от имени администратора гарантирует закрепление любых процессов",
    monitoring: "Наблюдение", hb_title: "Пульс наблюдателя", lang_title: "Язык интерфейса",
    offline: "Нет связи с сервером — перезапустите SlotLock от имени администратора",
    swap: "ОБМЕН",
    swap_title: "Мгновенно меняет распределение CPU между движками",
    interval: "Интервал закрепления", sec: "{n} с",
    apply_existing: "Также закреплять процессы, запущенные до старта программы",
    gpu_invert: "Соответствие GPU↔CPU инвертировано (доверяйте замеру)",
    gpu_invert_title: "Соответствие GPU↔CPU строится по firmware-соглашению (базы PCIe-окон по возрастанию ↔ NUMA-узлы по возрастанию); авторитетного API на этой машине нет. Если после переноса движка на другую сторону и перезапуска замер лучше — включите: измерение важнее вывода, все подсказки перевернутся сразу",
    setnote_notadmin: "Заметка: без прав администратора закрепление процессов с высоким уровнем целостности может отклоняться",
    events: "Поток событий",
    footer_html: "Принцип: <code>SetThreadGroupAffinity</code> перемещает потоки между группами процессоров — " +
      "Диспетчер задач и <code>--cpu-mask</code> в llama.cpp ограничены одной 64-ядерной группой " +
      "и не работают на этой машине (72 ядра, 2 группы).",
    st_idle: "Ожидание", st_watching: "Найден · не закреплён", st_pinned: "Закреплён",
    st_error: "Ошибка закрепления", st_disabled: "Отключён", st_paused: "Главный замок выкл.",
    lock_master: "Главный замок",
    lock_title: "Главный замок: выключение мгновенно останавливает ВСЁ закрепление (и ручное) — страховка при сбое запуска движка",
    paused_bar: "Главный замок ВЫКЛЮЧЕН — движки не закрепляются (ручное «Применить» тоже заблокировано). " +
      "Включите переключатель обратно или выполните <code>SlotLock.exe --resume</code>.",
    grace: "Задержка старта", ms: "мс",
    grace_title: "Задержка закрепления нового процесса движка; увеличьте, если движку вредна аффинность во время инициализации",
    gpu_ok: "GPU на той же стороне, что и движок (CPU{cpu}) ✓",
    gpu_warn: "GPU на CPU{suggest}, а движок закреплён на CPU{current} — трафик через межсоккетную шину тормозит всё",
    gpu_span: "GPU разбросаны по обоим CPU ({gpus}) — часть трафика идёт через шину сокетов; соберите на одной стороне",
    gpu_adopt: "Принять",
    gpu_sub: "NUMA-сторона GPU определена по окну шин его PCIe root complex (соглашение x86: окна назначаются по порядку сокетов)",
    mode_all: "ВСЕ",
    cpu_all: "все ядра",
    mode_all_title: "Режим всех ядер: потоки равномерно распределены по обоим CPU (перезакрепление каждую секунду). Включайте ради максимальной производительности одного движка; трафик GPU будет пересекать шину сокетов по замыслу. Нажмите CPU0/CPU1, чтобы вернуть закрепление на одну сторону",
    gpu_dual: "Режим всех ядер: потоки на обоих CPU — трафик через шину сокетов осознанный компромисс",
    mode_badge_d: "все",
    mode_d_title: "Раскладка на все ядра: потоки чередуются между группами процессоров, новые потоки закрепляются каждую секунду",
    mode_flat: "РОВНО",
    mode_flat_title: "Плоский режим: закрепление на выбранной стороне, но каждый поток получает собственное физическое ядро (сначала основные, затем братья) — убирает конкуренцию SMT-пар; выигрыш для малопоточных тяжёлых пулов (CPU-эксперты). При первом включении пары калибруются автоматически (~1 с, с контрольными прогонами); при неудаче — обычное закрепление и повтор позже",
    mode_badge_f: "ровно",
    mode_f_title: "Плоская раскладка: один работник на физическое ядро на закреплённой стороне, эксклюзивные юниты и L1/L2, перезакрепление каждую секунду",
    mode_flat2: "РОВНО×2",
    mode_flat2_title: "Двухсокетный плоский режим: оба CPU, по работнику на физическое ядро (основные чередуют сокеты, братья — только после всех 36 ядер) — полоса памяти обоих сокетов плюс ноль конкуренции SMT. Выгода зависит от того, лежат ли страницы модели на обоих узлах; стоит проверить руками",
    flat_calib_fail: "Калибровка SMT-пар не прошла (шум нагрузки?) — плоский режим пока работает как обычное закрепление, скоро повтор",
    card_lock: "Автозамок", apply_now: "Применить",
    threads: "Потоки <b>{ok}</b>/<b>{total}</b> закреплены на CPU{cpu}",
    no_pid: "Не запущен — захват при старте", pending: "ожидает",
    mode_badge_p: "P", mode_badge_t: "T",
    mode_p_title: "Процесс закреплён в группе (сильнейший режим; новые потоки наследуют)",
    mode_t_title: "Перезакрепление потоков каждую секунду (эквивалентный эффект)",
    sock_cpu: "Физический CPU {cpu}",
    sock_meta: "NUMA{cpu} · группа {group} · ядер: {cpus} · {mask}",
    watch_err: "Сбой наблюдателя: {err}",
    pid_fatal: "[{label}] pid {pid}: не удалось открыть — {err}",
    move_reject_hard: "[{label}] pid {pid}: перемещение группы процесса отклонено ({err}), массовые сбои закрепления потоков",
    move_reject_fallback: "[{label}] pid {pid}: процесс отказался менять группу (потоки в разных группах, ограничение Win32)" +
      " — включено ежеесекундное закрепление на уровне потоков, эффект эквивалентен",
    pin_partial_fail: "[{label}] pid {pid}: закреплено {ok}/{total}, сбои: {codes}",
    drift_fixed: "[{label}] pid {pid}: исправлен дрейф {drift} потоков → CPU{cpu}",
    pinned_new: "[{label}] новый процесс pid {pid}, закреплено {ok}/{total} потоков → CPU{cpu}",
    pid_exited: "[{label}] pid {pid} завершился",
    pid_preexist: "[{label}] обнаружен pid {pid}, запущенный до этой программы — по умолчанию не захватывается" +
      " (включите в настройках или нажмите «Применить»)",
    swap_done: "Обмен: {plan}",
    assigned: "{label} → CPU{cpu}",
    engine_lock_on: "{label}: автозамок включён",
    engine_lock_off: "{label}: автозамок выключен",
    apply_existing_on: "Автозахват ранее запущенных процессов включён",
    apply_existing_off: "Автозахват ранее запущенных процессов выключен",
    gpu_invert_on: "Соответствие GPU↔CPU инвертировано (замер важнее)",
    gpu_invert_off: "Соответствие GPU↔CPU возвращено к умолчанию",
    lock_on: "Главный замок включён — закрепление возобновлено",
    lock_off: "Главный замок выключен — всё закрепление приостановлено (страховка при сбое запуска движка; вернуть: SlotLock.exe --resume)",
    engine_mode_dual: "{label}: режим всех ядер включён (потоки распределены по обоим CPU)",
    engine_mode_single: "{label}: возвращено закрепление на одну сторону",
    engine_mode_flat: "{label}: плоский режим (по работнику на физическое ядро, та же сторона)",
    engine_mode_flatdual: "{label}: двухсокетный плоский режим (оба CPU, по работнику на ядро)",
    srv_shutdown: "Команда остановки получена — сервер завершает работу",
    dbg_ok: "SeDebugPrivilege включён (доступны службы и процессы SYSTEM)",
    dbg_no: "SeDebugPrivilege недоступен",
    boot_admin: "Slot Lock запущен (права администратора)",
    boot_user: "Slot Lock запущен (обычные права)",
    warn_notadmin: "Нет прав администратора: закрепление повышенных процессов может отклоняться",
    engine_init: "{label}: назначен CPU{cpu}, мониторинг {exes}",
    err_5: "Отказано в доступе (запустите от имени администратора или цель имеет более высокий уровень)",
    err_6: "Недопустимый дескриптор",
    err_87: "Недопустимый параметр",
    err_122: "Процесс в нескольких группах (норма, обработка по потокам)",
    err_193: "Недопустимый целевой процесс",
    err_generic: "ошибка Win32 {code}",
  },
};

/* 内置默认引擎名的本地化：默认名跟随语言；用户在 config.json 里
 * 自改的名字属于用户数据，任何语言下都原样显示。 */
const ENGINE_LABELS = (() => {
  const defs = {
    strata: { zh: "Strata 引擎", en: "Strata Engine", ru: "Движок Strata" },
    llama:  { zh: "Llama 引擎",  en: "Llama Engine",  ru: "Движок Llama" },
  };
  const map = {};
  for (const id in defs) {
    for (const l in defs[id]) map[defs[id][l]] = defs[id];
  }
  return map;
})();

function engLabel(label) {
  const hit = ENGINE_LABELS[label];
  return hit ? hit[I18n.lang] : label;
}

const I18n = {
  lang: null,
  serverLang: "auto",
  onChange: null, // app.js 挂钩：切换语言后重绘动态区域

  pick() {
    const saved = localStorage.getItem("slotlock.lang");
    if (saved && saved !== "auto" && I18N[saved]) return saved;
    if (this.serverLang !== "auto" && I18N[this.serverLang]) return this.serverLang;
    const nav = (navigator.language || "").toLowerCase();
    if (nav.startsWith("zh")) return "zh";
    if (nav.startsWith("ru")) return "ru";
    return "en";
  },

  init() {
    this.lang = this.pick();
    this.applyStatic();
    // 头部三语按钮
    document.querySelectorAll("#langSw button").forEach((b) => {
      b.addEventListener("click", () => this.set(b.dataset.lang, true));
      b.addEventListener("mouseenter", () => gsap.fromTo(b, { y: -1 }, { y: 0, duration: .25 }));
    });
    this.syncButtons();
  },

  set(lang, persist) {
    if (!I18N[lang] || lang === this.lang) return;
    this.lang = lang;
    if (persist) {
      localStorage.setItem("slotlock.lang", lang);
      fetch("/api/settings", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lang }),
      }).catch(() => {});
    }
    this.applyStatic();
    this.syncButtons();
    if (this.onChange) this.onChange(lang);
  },

  // 首帧拿到 state.lang 时调用：本机没显式选过语言才采纳服务器值
  adoptServer(serverLang) {
    if (localStorage.getItem("slotlock.lang")) return;
    if (serverLang === this.serverLang) return;
    this.serverLang = serverLang || "auto";
    const want = this.pick();
    if (want !== this.lang) {
      this.lang = want;
      this.applyStatic();
      this.syncButtons();
      if (this.onChange) this.onChange(want);
    }
  },

  syncButtons() {
    document.querySelectorAll("#langSw button").forEach((b) =>
      b.classList.toggle("on", b.dataset.lang === this.lang));
  },

  applyStatic() {
    const set = (sel, attr, fn) => document.querySelectorAll(sel).forEach((el) =>
      fn(el, this.t(el.getAttribute(attr)), el.dataset));
    set("[data-i18n]", "data-i18n", (el, s) => { el.textContent = s; });
    set("[data-i18n-html]", "data-i18n-html", (el, s) => { el.innerHTML = s; });
    set("[data-i18n-title]", "data-i18n-title", (el, s) => { el.title = s; });
    document.querySelectorAll("#intervalSel option").forEach((o) => {
      o.textContent = this.t("sec", { n: String(o.value / 1000) });
    });
    document.documentElement.lang = this.lang === "zh" ? "zh-CN" : this.lang;
    document.title = this.t("doc_title");
  },

  t(key, params) {
    const table = I18N[this.lang] || I18N.zh;
    let s = table[key];
    if (s == null) s = I18N.zh[key];
    if (s == null) return key;
    if (params) {
      s = s.replace(/\{(\w+)\}/g, (m, k) => {
        const v = params[k];
        if (v == null) return m;
        return String(v);
      });
    }
    return s;
  },

  err(code) {
    const table = I18N[this.lang] || I18N.zh;
    const hit = table["err_" + code] || I18N.zh["err_" + code];
    return hit || this.t("err_generic", { code });
  },

  // codes: [[code,count],...] → "拒绝访问×2，参数错误×1"
  codes(list) {
    const j = (I18N[this.lang] || I18N.zh).joiner;
    return list.map((cn) => this.err(cn[0]) + "×" + cn[1]).join(j);
  },

  // 事件流条目 → 文本（log 数组里的 {key,params}）
  logText(entry) {
    if (!entry.key) return entry.msg || "";
    const p = Object.assign({}, entry.params);
    if (p.err != null && typeof p.err === "number") p.err = this.err(p.err);
    if (p.codes) p.codes = this.codes(p.codes);
    if (p.label != null) p.label = engLabel(p.label);
    if (Array.isArray(p.plan)) {
      p.plan = p.plan.map((s) => {
        for (const name in ENGINE_LABELS) {
          if (s.indexOf(name) !== -1) s = s.split(name).join(engLabel(name));
        }
        return s;
      }).join((I18N[this.lang] || I18N.zh).joiner);
    }
    return this.t(entry.key, p);
  },
};

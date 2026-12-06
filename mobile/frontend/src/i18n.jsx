import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

const STORAGE_KEY = "fieldecho_lang";
const LANGS = ["km", "en"];

// Khmer strings are machine-drafted and pending native-speaker review
// (see .agents/tasks/khmer-ai-voice-chat/khmer_review.md).
const km = {
  "lang.toggleTitle": "Switch to English",

  "pill.demoFlying": "សាកល្បង • កំពុងហោះ",
  "pill.demoReady": "សាកល្បង • រួចរាល់",
  "pill.live": "FPV ផ្ទាល់",
  "pill.waiting": "កំពុងរង់ចាំ",
  "pill.e88Waiting": "កំពុងរង់ចាំ E88",

  "app.brandSub": "AI ស្លឹកស្រូវ • ពិនិត្យស្លឹក",
  "app.fpvView": "ទិដ្ឋភាពហោះ FPV",
  "app.droneSetup": "កំណត់ដ្រូន",
  "app.telegram": "តេឡេក្រាម",
  "app.aiChat": "ជជែកជាមួយ AI",
  "app.leafFrame": "រូបស្លឹក និងការកាត់រូប",
  "app.resetCrop": "ដាក់ប្រអប់កាត់ឡើងវិញ",
  "app.selectSample": "-- ជ្រើសរើសគំរូស្លឹកសាកល្បង --",
  "app.cameraPhoto": "កាមេរ៉ា / រូបថត",
  "app.analyzing": "កំពុងវិភាគ...",
  "app.analyze": "វិភាគស្លឹក",
  "alert.analysisFailed": "ការវិភាគបានបរាជ័យ៖ {error}",
  "alert.flushed": "បានផ្ញើការជូនដំណឹងក្នុងជួរ {sent}។ នៅសល់៖ {remaining}",

  "tg.status.configure": "សូមកំណត់ Token ពី @BotFather និង Chat ID ក្នុងការកំណត់តេឡេក្រាម។",
  "tg.status.sent": "បានផ្ញើការជូនដំណឹងទៅតេឡេក្រាមហើយ!",
  "tg.status.queued": "គ្មានអ៊ីនធឺណិត (កំពុងភ្ជាប់ Wi-Fi ដ្រូន?)៖ បានរក្សាការជូនដំណឹងទុកក្នុងម៉ាស៊ីន។",
  "tg.status.failed": "ការផ្ញើការជូនដំណឹងតាមតេឡេក្រាមបានបរាជ័យ។",

  "analysis.title": "ការវិភាគជំងឺ និងការជូនដំណឹង",
  "analysis.cropAlt": "រូបស្លឹកស្រូវដែលបានកាត់",
  "analysis.placeholderPre": "ដាក់ប្រអប់កាត់ពណ៌បៃតងលើស្លឹកស្រូវ រួចចុច ",
  "analysis.placeholderBtn": "វិភាគស្លឹក",
  "analysis.placeholderPost": "។",
  "analysis.awaiting": "រង់ចាំការស្កេន",
  "analysis.noLeaf": "មិនទាន់វិភាគស្លឹកនៅឡើយ",
  "analysis.uncertainTop": "មិនច្បាស់ (លទ្ធផលខ្ពស់បំផុត៖ {label})",
  "analysis.supports":
    "គាំទ្រជំងឺក្រៀមស្លឹកបាក់តេរី ជំងឺប្លាស ជំងឺចំណុចត្នោត និងជំងឺទុងហ្គ្រោ។ ការស្កេនដែលមានភាពជឿជាក់ទាប (<60%) ត្រូវបានសម្គាល់ថា មិនច្បាស់។",
  "analysis.probs": "ប្រូបាប៊ីលីតេតាមប្រភេទជំងឺ",
  "analysis.action": "វិធានការណែនាំ",
  "analysis.actionDefault": "សូមវិភាគស្លឹក ដើម្បីមើលការណែនាំសម្រាប់ស្រែ។",
  "analysis.dispatch": "ផ្ញើការជូនដំណឹងតាមតេឡេក្រាម",
  "analysis.notePlaceholder": "កំណត់ចំណាំស្រែ (ស្រេចចិត្ត ឧ. ក្បាលដី A - ខាងជើង)",
  "analysis.sending": "កំពុងផ្ញើ...",
  "analysis.send": "ផ្ញើទៅតេឡេក្រាម",
  "analysis.flush": "ផ្ញើសារក្នុងជួរ ({count})",

  "fpv.streamAlt": "វីដេអូ FPV ផ្ទាល់ពីដ្រូន",
  "fpv.captureZone": "តំបន់ថត",
  "fpv.resizeTitle": "អូសដើម្បីប្ដូរទំហំតំបន់ថត",
  "fpv.sampleAria": "គំរូស្លឹកសាកល្បង",
  "fpv.scoutOn": "ស្កេនស្វ័យប្រវត្តិ៖ បើក",
  "fpv.scoutOff": "ស្កេនស្វ័យប្រវត្តិ៖ បិទ",
  "fpv.scoutTitle": "ស្កេនតំបន់ថតជាបន្តបន្ទាប់ ដើម្បីរកជំងឺស្លឹក",
  "fpv.centerBox": "ដាក់ប្រអប់កណ្ដាល",
  "fpv.centerTitle": "ដាក់តំបន់ថតនៅកណ្ដាលវិញ",
  "fpv.fit": "បង្រួម",
  "fpv.fill": "ពេញអេក្រង់",
  "fpv.fitTitle": "ប្ដូររបៀបបង្ហាញវីដេអូ",
  "fpv.leafLab": "ពិនិត្យស្លឹក",
  "fpv.setup": "កំណត់",
  "fpv.telegram": "តេឡេក្រាម",
  "fpv.aiChat": "ជជែក AI",
  "fpv.detected": "រកឃើញ",
  "fpv.inZone": "ក្នុងតំបន់ថត",
  "fpv.lockScan": "ចាប់យក និងស្កេន",
  "fpv.uncertainLeaf": "ស្លឹកមិនច្បាស់",
  "fpv.scanComplete": "ស្កេនស្លឹករួចរាល់",
  "fpv.details": "ព័ត៌មានលម្អិត",
  "fpv.sending": "កំពុងផ្ញើ...",
  "fpv.alert": "ជូនដំណឹង",
  "fpv.askAi": "សួរ AI",
  "fpv.dismiss": "បិទ",
  "fpv.takeoff": "ហោះឡើង",
  "fpv.land": "ចុះចត",
  "fpv.calibrate": "តម្រឹម",
  "fpv.stop": "ឈប់ភ្លាម",
  "fpv.scanning": "កំពុងស្កេនស្លឹក...",
  "fpv.captureScan": "ថត និងស្កេនស្លឹក",

  "tgModal.title": "ការកំណត់ Bot តេឡេក្រាម (@BotFather)",
  "tgModal.guide": "របៀបបង្កើត Bot និងយក Chat ID (៣ ជំហាន)",
  "tgModal.step1":
    "បើកតេឡេក្រាម ស្វែងរក **@BotFather** ផ្ញើ `/newbot` ដាក់ឈ្មោះ Bot របស់អ្នក (ឧ. *FieldEcho Alert*) ហើយចម្លង **Bot Token**។",
  "tgModal.step2": "ស្វែងរក Bot ថ្មីរបស់អ្នកតាមឈ្មោះអ្នកប្រើ ហើយចុច **Start** (ផ្ញើសារណាមួយ ដូចជា `hi`)។",
  "tgModal.step3": "ផ្ញើសារទៅ **@userinfobot** ក្នុងតេឡេក្រាម ដើម្បីយក **Chat ID** ជាលេខរបស់អ្នក (ឬប្រើ ID របស់ក្រុម)។",
  "tgModal.botToken": "Bot Token",
  "tgModal.savedToken": "បានរក្សាទុក ({masked})",
  "tgModal.chatId": "Chat ID",
  "tgModal.chatIdPlaceholder": "ឧ. 987654321",
  "tgModal.threshold": "កម្រិតភាពជឿជាក់",
  "tgModal.autoAlert": "ផ្ញើការជូនដំណឹងតាមតេឡេក្រាមដោយស្វ័យប្រវត្តិ នៅពេលរកឃើញជំងឺលើសកម្រិតកំណត់",
  "tgModal.connected": "ភ្ជាប់បានហើយ! សារសាកល្បងត្រូវបានផ្ញើពី @{bot}។",
  "tgModal.testing": "កំពុងសាកល្បង...",
  "tgModal.saveTest": "រក្សាទុក និងសាកល្បង Bot",
  "tgModal.save": "រក្សាទុក",

  "drone.title": "ការភ្ជាប់ E88 Pro (B09H2626X4)",
  "drone.note":
    "**កំណត់ចំណាំពិតៗ៖** E88 Pro មិនមាន SDK ផ្លូវការទេ។ ភ្ជាប់ទូរស័ព្ទ/Mac របស់អ្នកទៅ Wi-Fi hotspot របស់វា (ឧ. `FLOW-xxxxxx` ឬ `WiFi_4K_xxxxxx`) រួចពិនិត្យការភ្ជាប់ខាងក្រោម។ ប្រើ **របៀបសាកល្បង** គ្រប់ពេល ដើម្បីបង្ហាញដោយមិនចាំបាច់ហោះ។",
  "drone.mode": "របៀបដំណើរការ",
  "drone.modeDemo": "របៀបសាកល្បង (ទិន្នន័យគំរូ / កាមេរ៉ា)",
  "drone.modeLive": "របៀបផ្ទាល់ E88 Pro តាម Wi-Fi (UDP + RTSP)",
  "drone.preset": "ការកំណត់ Firmware ស្រាប់",
  "drone.presetWifiUav": "E88 Pro / WiFi UAV (192.168.1.1:8800)",
  "drone.presetLegacy": "E88 / E58 ប្រភេទផ្សេង (192.168.0.1:8090)",
  "drone.presetCustom": "IP / Port ផ្ទាល់ខ្លួន",
  "drone.ip": "IP ដ្រូន",
  "drone.udpPort": "Port បញ្ជា UDP",
  "drone.rtspUrl": "URL វីដេអូ RTSP",
  "drone.probing": "កំពុងពិនិត្យ...",
  "drone.probe": "ពិនិត្យការភ្ជាប់",
  "drone.apply": "អនុវត្តការកំណត់",

  "chat.title": "ជំនួយការ AI FieldEcho",
  "chat.close": "បិទ",
  "chat.noScan": "មិនទាន់មានការស្កេន",
  "chat.uncertain": "មិនច្បាស់",
  "chat.checking": "កំពុងពិនិត្យ AI...",
  "chat.online": "AI អនឡាញ",
  "chat.offline": "AI ក្រៅបណ្ដាញ",
  "chat.greeting":
    "សួស្ដី! ខ្ញុំជាជំនួយការ AI របស់ FieldEcho។ សួរខ្ញុំអំពីជំងឺស្លឹកស្រូវ ឬលទ្ធផលស្កេនចុងក្រោយ ដោយវាយអក្សរ ឬនិយាយ។",
  "chat.suggested": "សំណួរណែនាំ",
  "chat.placeholder": "វាយសំណួររបស់អ្នក...",
  "chat.send": "ផ្ញើ",
  "chat.micTitle": "ចុចដើម្បីថតសំឡេង",
  "chat.stopTitle": "ចុចដើម្បីឈប់ថត",
  "chat.recording": "កំពុងថត... {seconds}វិ (ចុចម្ដងទៀតដើម្បីផ្ញើ)",
  "chat.micInsecure": "មីក្រូហ្វូនត្រូវការ HTTPS ឬ localhost។ សូមវាយសំណួររបស់អ្នកជាអក្សរ។",
  "chat.micAsrOffline": "សំឡេង AI កំពុងក្រៅបណ្ដាញ សូមវាយសំណួររបស់អ្នកជាអក្សរ។",
  "chat.micUnsupported": "កម្មវិធីរុករកនេះមិនគាំទ្រការថតសំឡេងទេ។ សូមវាយសំណួររបស់អ្នកជាអក្សរ។",
  "chat.micDenied": "មិនអាចប្រើមីក្រូហ្វូនបានទេ។ សូមអនុញ្ញាតឱ្យប្រើមីក្រូហ្វូន។",
  "chat.voiceMessage": "(សារជាសំឡេង)",
  "chat.thinking": "កំពុងគិត...",
  "chat.transcribing": "កំពុងស្ដាប់ និងគិត...",
  "chat.error": "មានបញ្ហា៖ {error}",
  "chat.listen": "ស្ដាប់",
  "chat.pause": "ផ្អាក",
  "chat.preparingAudio": "កំពុងរៀបចំសំឡេង...",
  "chat.audioFailed": "មិនអាចចាក់សំឡេងបានទេ។",
};

const en = {
  "lang.toggleTitle": "ប្ដូរទៅភាសាខ្មែរ",

  "pill.demoFlying": "DEMO • FLYING",
  "pill.demoReady": "DEMO READY",
  "pill.live": "LIVE FPV",
  "pill.waiting": "WAITING",
  "pill.e88Waiting": "E88 WAITING",

  "app.brandSub": "Rice Leaf AI • Leaf Lab",
  "app.fpvView": "FPV Flight View",
  "app.droneSetup": "Drone Setup",
  "app.telegram": "Telegram",
  "app.aiChat": "AI Chat",
  "app.leafFrame": "Leaf Frame & Cropper",
  "app.resetCrop": "Reset Crop",
  "app.selectSample": "-- Select Demo Leaf Sample --",
  "app.cameraPhoto": "Camera / Photo",
  "app.analyzing": "Analyzing...",
  "app.analyze": "Analyze Leaf Crop",
  "alert.analysisFailed": "Analysis failed: {error}",
  "alert.flushed": "Sent {sent} queued alert(s). Remaining: {remaining}",

  "tg.status.configure": "Configure @BotFather token & chat ID in Telegram settings.",
  "tg.status.sent": "Alert sent to Telegram!",
  "tg.status.queued": "Offline (Drone Wi-Fi?): Alert queued locally.",
  "tg.status.failed": "Telegram alert failed.",

  "analysis.title": "Disease Analysis & Alerts",
  "analysis.cropAlt": "Cropped Rice Leaf",
  "analysis.placeholderPre": "Position the green crop box over a rice leaf and tap ",
  "analysis.placeholderBtn": "Analyze Crop",
  "analysis.placeholderPost": ".",
  "analysis.awaiting": "Awaiting Scan",
  "analysis.noLeaf": "No leaf analyzed yet",
  "analysis.uncertainTop": "Uncertain (Top: {label})",
  "analysis.supports":
    "Supports Bacterial Blight, Blast, Brown Spot, and Tungro. Low-confidence scans (<60%) are flagged as Uncertain.",
  "analysis.probs": "Class Probabilities",
  "analysis.action": "Recommended Action",
  "analysis.actionDefault": "Run an analysis to view field recommendations.",
  "analysis.dispatch": "Telegram Alert Dispatch",
  "analysis.notePlaceholder": "Optional field note (e.g. Plot A - North)",
  "analysis.sending": "Sending...",
  "analysis.send": "Send to Telegram",
  "analysis.flush": "Flush Queued ({count})",

  "fpv.streamAlt": "Live Drone FPV Feed",
  "fpv.captureZone": "CAPTURE ZONE",
  "fpv.resizeTitle": "Drag to resize capture zone",
  "fpv.sampleAria": "Demo leaf sample",
  "fpv.scoutOn": "Scout: ON",
  "fpv.scoutOff": "Scout: OFF",
  "fpv.scoutTitle": "Continuously scan capture zone for leaf diseases",
  "fpv.centerBox": "Center Box",
  "fpv.centerTitle": "Reset capture zone to center",
  "fpv.fit": "Fit",
  "fpv.fill": "Fill",
  "fpv.fitTitle": "Toggle video fit",
  "fpv.leafLab": "Leaf Lab",
  "fpv.setup": "Setup",
  "fpv.telegram": "Telegram",
  "fpv.aiChat": "AI Chat",
  "fpv.detected": "Detected",
  "fpv.inZone": "in capture zone",
  "fpv.lockScan": "Lock & Scan",
  "fpv.uncertainLeaf": "Uncertain Leaf",
  "fpv.scanComplete": "Leaf scan complete",
  "fpv.details": "Details",
  "fpv.sending": "Sending...",
  "fpv.alert": "Alert",
  "fpv.askAi": "Ask AI",
  "fpv.dismiss": "Dismiss",
  "fpv.takeoff": "Takeoff",
  "fpv.land": "Land",
  "fpv.calibrate": "Calibrate",
  "fpv.stop": "STOP",
  "fpv.scanning": "Scanning Leaf...",
  "fpv.captureScan": "Capture & Scan Leaf",

  "tgModal.title": "Telegram Bot Setup (@BotFather)",
  "tgModal.guide": "How to create your Bot & get Chat ID (3 steps)",
  "tgModal.step1":
    "Open Telegram, search **@BotFather**, send `/newbot`, name your bot (e.g. *FieldEcho Alert*), and copy the **Bot Token**.",
  "tgModal.step2": "Search your new bot by username and tap **Start** (send any message like `hi`).",
  "tgModal.step3": "Message **@userinfobot** on Telegram to get your numeric **Chat ID** (or use a group ID).",
  "tgModal.botToken": "Bot Token",
  "tgModal.savedToken": "Saved ({masked})",
  "tgModal.chatId": "Chat ID",
  "tgModal.chatIdPlaceholder": "e.g. 987654321",
  "tgModal.threshold": "Confidence Threshold",
  "tgModal.autoAlert": "Auto-send Telegram alert whenever a disease is detected above threshold",
  "tgModal.connected": "Connected! Test message sent from @{bot}.",
  "tgModal.testing": "Testing...",
  "tgModal.saveTest": "Save & Test Bot",
  "tgModal.save": "Save",

  "drone.title": "E88 Pro (B09H2626X4) Connection",
  "drone.note":
    "**Honest Setup Note:** The E88 Pro has no official SDK. Connect your phone/Mac to its Wi-Fi hotspot (e.g. `FLOW-xxxxxx` or `WiFi_4K_xxxxxx`), then probe the connection below. Use **Demo Mode** anytime to present without flying.",
  "drone.mode": "Operating Mode",
  "drone.modeDemo": "Demo Simulation Mode (Dataset / Camera)",
  "drone.modeLive": "Live E88 Pro Wi-Fi Mode (UDP + RTSP)",
  "drone.preset": "Firmware Preset",
  "drone.presetWifiUav": "E88 Pro / WiFi UAV (192.168.1.1:8800)",
  "drone.presetLegacy": "E88 / E58 Variant (192.168.0.1:8090)",
  "drone.presetCustom": "Custom IP / Port",
  "drone.ip": "Drone IP",
  "drone.udpPort": "UDP Control Port",
  "drone.rtspUrl": "RTSP Video URL",
  "drone.probing": "Probing...",
  "drone.probe": "Probe Connection",
  "drone.apply": "Apply Settings",

  "chat.title": "FieldEcho AI Assistant",
  "chat.close": "Close",
  "chat.noScan": "No scan yet",
  "chat.uncertain": "Uncertain",
  "chat.checking": "Checking AI...",
  "chat.online": "AI online",
  "chat.offline": "AI offline",
  "chat.greeting":
    "Hello! I'm the FieldEcho AI assistant. Ask me about rice leaf diseases or the last scan, by typing or speaking.",
  "chat.suggested": "Suggested questions",
  "chat.placeholder": "Type your question...",
  "chat.send": "Send",
  "chat.micTitle": "Tap to record your voice",
  "chat.stopTitle": "Tap to stop recording",
  "chat.recording": "Recording... {seconds}s (tap again to send)",
  "chat.micInsecure": "The microphone needs HTTPS or localhost. Please type your question.",
  "chat.micAsrOffline": "AI voice is offline. Please type your question.",
  "chat.micUnsupported": "This browser cannot record audio. Please type your question.",
  "chat.micDenied": "Cannot use the microphone. Please allow microphone access.",
  "chat.voiceMessage": "(voice message)",
  "chat.thinking": "Thinking...",
  "chat.transcribing": "Listening and thinking...",
  "chat.error": "Error: {error}",
  "chat.listen": "Listen",
  "chat.pause": "Pause",
  "chat.preparingAudio": "Preparing audio...",
  "chat.audioFailed": "Could not play audio.",
};

const DICTIONARIES = { km, en };

function readStoredLang() {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (LANGS.includes(stored)) return stored;
  } catch (_) {}
  return "km";
}

const I18nContext = createContext(null);

export function LangProvider({ children }) {
  const [lang, setLangState] = useState(readStoredLang);

  useEffect(() => {
    document.documentElement.lang = lang;
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch (_) {}
  }, [lang]);

  const setLang = useCallback((next) => {
    if (LANGS.includes(next)) setLangState(next);
  }, []);

  const t = useCallback(
    (key, vars) => {
      let text = DICTIONARIES[lang][key] ?? DICTIONARIES.en[key] ?? key;
      if (vars) {
        text = text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? String(vars[name]) : match));
      }
      return text;
    },
    [lang]
  );

  const value = useMemo(() => ({ lang, setLang, t }), [lang, setLang, t]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used inside <LangProvider>");
  return ctx;
}

export function LangToggle({ className = "hud-pill-btn" }) {
  const { lang, setLang, t } = useI18n();
  return (
    <button
      className={`${className} lang-toggle`}
      onClick={() => setLang(lang === "km" ? "en" : "km")}
      title={t("lang.toggleTitle")}
      lang={lang === "km" ? "en" : "km"}
    >
      {lang === "km" ? "EN" : "ខ្មែរ"}
    </button>
  );
}

// Renders **bold**, *italic* and `code` markers used in dictionary strings.
export function RichText({ text }) {
  const parts = text.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return <code key={i}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return <em key={i}>{part.slice(1, -1)}</em>;
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

// Advisory for the active language: advisory_kh in Khmer mode, falling back to the English advisory.
export function pickAdvisory(analysis, lang) {
  if (!analysis) return null;
  if (lang === "km" && analysis.advisory_kh) return analysis.advisory_kh;
  return analysis.advisory || null;
}

// Display name of a model label: label_kh from the probabilities list in Khmer mode, else the raw label.
export function labelName(analysis, label, lang) {
  if (lang !== "km" || !label) return label;
  const item = analysis?.probabilities?.find((p) => p.label === label);
  return item?.label_kh || label;
}

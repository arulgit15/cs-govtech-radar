/**
 * CS GovTech Radar - Zero-Cost Exact-IST GitHub Actions Dispatcher
 *
 * Why this exists:
 * GitHub Actions' built-in `on: schedule:` often skips or delays runs by hours on free runners,
 * whereas `workflow_dispatch` starts in ~3 seconds every time.
 *
 * Setup (2 minutes inside your CS GovTech Radar Google Sheet):
 * 1. Extensions -> Apps Script -> paste this file and Save.
 * 2. Project Settings (gear icon) -> Script Properties -> Add script property:
 *      Key:   GITHUB_PAT
 *      Value: <GitHub Fine-grained PAT with Actions Read/Write on arulgit15/cs-govtech-radar>
 * 3. Select `installScheduleTriggers` from the top dropdown and click Run (authorize once).
 */

const GH_REPO = "arulgit15/cs-govtech-radar";

function dispatchWorkflow(workflowFile, inputs) {
  const token = PropertiesService.getScriptProperties().getProperty("GITHUB_PAT");
  if (!token) {
    throw new Error("Missing GITHUB_PAT in Apps Script -> Project Settings -> Script Properties.");
  }
  const url = "https://api.github.com/repos/" + GH_REPO + "/actions/workflows/" + workflowFile + "/dispatches";
  const payload = { ref: "main" };
  if (inputs) {
    payload.inputs = inputs;
  }
  const resp = UrlFetchApp.fetch(url, {
    method: "post",
    contentType: "application/json",
    headers: {
      Authorization: "Bearer " + token,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
    },
    payload: JSON.stringify(payload),
    muteHttpExceptions: true,
  });
  const code = resp.getResponseCode();
  if (code !== 204) {
    Logger.log("Dispatch warning (" + workflowFile + "): HTTP " + code + " -> " + resp.getContentText());
  } else {
    Logger.log("Dispatched " + workflowFile + " cleanly (HTTP 204).");
  }
}

function triggerVipBreakingRadar() {
  const hourIst = Number(Utilities.formatDate(new Date(), "Asia/Kolkata", "H"));
  if (hourIst >= 8 && hourIst <= 22) {
    dispatchWorkflow("01b_vip_breaking_radar.yml");
  }
}

function triggerFullRadarScan() {
  dispatchWorkflow("01_radar_scan.yml");
}

function triggerDailyUpload() {
  dispatchWorkflow("02_produce_and_upload.yml", { slot_mode: "auto", max_daily_long: "2", max_daily_short: "2" });
}

function triggerShortSlot() {
  dispatchWorkflow("02_produce_and_upload.yml", { slot_mode: "short_only", max_daily_long: "2", max_daily_short: "2" });
}

function triggerLongSlot() {
  dispatchWorkflow("02_produce_and_upload.yml", { slot_mode: "long_only", max_daily_long: "2", max_daily_short: "2" });
}

function triggerIcarClassSlot() {
  dispatchWorkflow("04_icar_class_schedule.yml", { max_daily_classes: "3" });
}

function triggerLifecycleSync() {
  dispatchWorkflow("03_lifecycle_analytics.yml");
}

function installScheduleTriggers() {
  // Remove old project triggers to prevent duplicates
  ScriptApp.getProjectTriggers().forEach(function (t) {
    ScriptApp.deleteTrigger(t);
  });

  // VIP Breaking CS Radar: every 30 mins (active 08:00-22:59 IST)
  ScriptApp.newTrigger("triggerVipBreakingRadar").timeBased().everyMinutes(30).create();

  // Full 125-Portal Sweep: every 6 hours
  ScriptApp.newTrigger("triggerFullRadarScan").timeBased().everyHours(6).create();

  // Staggered Daily Growth Cadence: 2 Shorts + 2 Longs (Live Jobs)
  ScriptApp.newTrigger("triggerShortSlot").timeBased().atHour(7).everyDays(1).inTimezone("Asia/Kolkata").create();   // 07:xx AM IST Short #1
  ScriptApp.newTrigger("triggerLongSlot").timeBased().atHour(11).everyDays(1).inTimezone("Asia/Kolkata").create();   // 11:xx AM IST Long #1 (Live/Top-5)
  ScriptApp.newTrigger("triggerShortSlot").timeBased().atHour(16).everyDays(1).inTimezone("Asia/Kolkata").create();  // 04:xx PM IST Short #2
  ScriptApp.newTrigger("triggerLongSlot").timeBased().atHour(20).everyDays(1).inTimezone("Asia/Kolkata").create();   // 08:xx PM IST Long #2 (Live/Compilation)

  // Dedicated ICAR Paper-II IT Class Series: 3 Classes / Day (isolated slots)
  ScriptApp.newTrigger("triggerIcarClassSlot").timeBased().atHour(9).everyDays(1).inTimezone("Asia/Kolkata").create();   // 09:xx AM IST ICAR Class #1
  ScriptApp.newTrigger("triggerIcarClassSlot").timeBased().atHour(14).everyDays(1).inTimezone("Asia/Kolkata").create();  // 02:xx PM IST ICAR Class #2
  ScriptApp.newTrigger("triggerIcarClassSlot").timeBased().atHour(21).everyDays(1).inTimezone("Asia/Kolkata").create();  // 09:xx PM IST ICAR Class #3

  // Lifecycle & Analytics Sync: 08:xx AM IST daily
  ScriptApp.newTrigger("triggerLifecycleSync").timeBased().atHour(8).everyDays(1).inTimezone("Asia/Kolkata").create();

  Logger.log("Installed 10 exact-IST triggers (2 Long + 2 Short Live Jobs + 3 ICAR IT Classes/day).");
}

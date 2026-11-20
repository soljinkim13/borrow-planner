import { api } from "./api.js";
import { calendarView, clock, esc, errorView, loadError, logView, logsView, notice, planView, plansView, progress, resultView } from "./views.js";

const $ = (selector) => document.querySelector(selector);
const plannerForm = $("#conditions");
const composer = $("#composer");
const results = $("#results");
const dialog = $("#delete-dialog");
const firstResult = results.innerHTML;
const state = {
  item: null, period: "days", chat: null, messages: [], selected: null, plan: null,
  plans: [], filter: "all", showAll: false, routeVersion: 0, busy: false,
};

const koreaToday = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit" }).format();
for (const input of [$("#pickup-date"), $("#alternate-date"), $("#needed-until"), $("#return-date")]) input.min = koreaToday;
const local = (date, time) => date && time ? date + "T" + time + ":00+09:00" : null;
const datePart = (value) => value?.slice(0, 10) || "";
const timePart = (value) => value ? clock(value) : "";
const pathId = (id) => encodeURIComponent(id);
const collection = () => location.pathname.split("/").filter(Boolean);

function calendarWeek() {
  const requested = new URLSearchParams(location.search).get("week");
  const chosen = requested && /^\d{4}-\d{2}-\d{2}$/.test(requested) && Number.isFinite(Date.parse(requested))
    ? requested : koreaToday;
  const monday = new Date(chosen + "T00:00:00Z");
  monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
  return Array.from({ length: 9 }, (_, index) => {
    const date = new Date(monday);
    date.setUTCDate(date.getUTCDate() + (index === 0 ? -7 : index - 1));
    return date.toISOString().slice(0, 10);
  });
}

function activateItem(kind) {
  state.item = kind;
  plannerForm.hidden = !kind;
  const isChair = kind === "manual_wheelchair";
  $("#wheelchair-fields").hidden = !isChair;
  $("#drill-fields").hidden = isChair;
  $("#district").required = isChair;
  $("#role").required = isChair;
  $("#eligibility").required = kind === "electric_drill";
  for (const button of document.querySelectorAll("[data-item]")) {
    const selected = button.dataset.item === kind;
    button.classList.toggle("on", selected);
    button.setAttribute("aria-pressed", selected);
  }
  activatePeriod(state.period);
}

function activatePeriod(kind) {
  state.period = kind;
  $("#borrow-days").hidden = $("#needed-until").required = kind === "until";
  $("#needed-until").hidden = $("#borrow-days").required = kind === "days";
  for (const button of document.querySelectorAll("[data-period]")) {
    const selected = button.dataset.period === kind;
    button.classList.toggle("on", selected);
    button.setAttribute("aria-pressed", selected);
  }
}

function formConditions() {
  const form = new FormData(plannerForm);
  const pickup = form.get("pickup_date");
  const alternate = form.get("alternate_date");
  const start = form.get("start_at");
  const end = form.get("end_at");
  if (end <= start) throw new Error("가능 시간 끝은 시작보다 늦어야 합니다.");
  if (alternate && alternate <= pickup) throw new Error("다른 방문 가능 날짜는 첫 방문일보다 이후로 입력해 주세요.");
  const makeWindow = (date) => ({ start_at: local(date, start), end_at: local(date, end) });
  const selectedPlace = state.chat?.conditions.origin_query === form.get("origin").trim() ? state.chat.conditions.origin_place_id : null;
  const context = {
    item_type: state.item,
    origin_query: form.get("origin").trim(),
    origin_place_id: selectedPlace,
    pickup_windows: alternate ? [makeWindow(pickup), makeWindow(alternate)] : [makeWindow(pickup)],
    needed_by: form.get("deadline_at") ? local(pickup, form.get("deadline_at")) : local(alternate || pickup, end),
    borrow_days: state.period === "days" ? Number(form.get("borrow_days")) : null,
    needed_until: state.period === "until" ? local(form.get("needed_until"), "23:59") : null,
    max_drive_min: form.get("max_drive_min") ? Number(form.get("max_drive_min")) : null,
    allowed_districts: form.has("expand") ? ["관악구"] : [],
  };
  if (state.item === "manual_wheelchair") {
    context.resident_district = form.get("resident_district");
    context.collector_role = form.get("collector_role");
  } else {
    context.eligibility_context = form.get("eligibility_context").trim();
    const returnFields = ["return_date", "return_start", "return_end"].map((field) => form.get(field));
    if (returnFields.some(Boolean)) {
      const [date, from, to] = returnFields;
      if (!date || !from || !to || to <= from) throw new Error("반납 희망일과 시작·종료 시각을 확인해 주세요.");
      context.return_window = { start_at: local(date, from), end_at: local(date, to) };
    } else {
      context.return_window = null;
    }
  }
  return context;
}

function fillConditions(context) {
  if (!context.item_type) return;
  activateItem(context.item_type);
  const [first, second] = context.pickup_windows ?? [];
  const automaticDeadline = second?.end_at || first?.end_at;
  const values = {
    origin: context.origin_query,
    "pickup-date": datePart(first?.start_at),
    "start-time": timePart(first?.start_at),
    "end-time": timePart(first?.end_at),
    "deadline-time": context.needed_by === automaticDeadline ? "" : timePart(context.needed_by),
    "drive-limit": context.max_drive_min,
    "borrow-days": context.borrow_days,
    "needed-until": datePart(context.needed_until),
    district: context.resident_district,
    role: context.collector_role,
    eligibility: context.eligibility_context,
    "alternate-date": datePart(second?.start_at),
    "return-date": datePart(context.return_window?.start_at),
    "return-start": timePart(context.return_window?.start_at),
    "return-end": timePart(context.return_window?.end_at),
  };
  for (const [id, value] of Object.entries(values)) document.getElementById(id).value = value ?? "";
  plannerForm.elements.expand.checked = context.allowed_districts?.includes("관악구") ?? false;
  activatePeriod(context.needed_until ? "until" : "days");
}

function drawMessages() {
  $("#messages").innerHTML = state.messages.map(([person, message]) => `<li class="msg ${person}">${esc(message)}</li>`).join("");
}

function drawResults() {
  results.innerHTML = state.chat ? resultView(state.chat, state.selected, state.showAll) : firstResult;
}

function feedback(place, markup) {
  const element = document.getElementById(place);
  if (element) element.innerHTML = markup;
}

function recordChat(reply, message, updateConditions) {
  state.chat = reply;
  state.selected = null;
  state.showAll = false;
  if (message) state.messages.push(["me", message]);
  state.messages.push(["ai", reply.answer]);
  if (updateConditions) fillConditions(reply.conditions);
  drawMessages();
  drawResults();
}

async function busy(action, context) {
  if (state.busy) return;
  state.busy = true;
  const controls = [...document.querySelectorAll(".screen.on button:not([disabled])")];
  controls.forEach((button) => { button.disabled = true; });
  try {
    await action();
  } catch (error) {
    feedback(context, errorView(error.message));
  } finally {
    state.busy = false;
    controls.forEach((button) => { button.disabled = false; });
  }
}

async function sendChat(payload, label, updateConditions, clearInput = false) {
  const routeVersion = state.routeVersion;
  await busy(async () => {
    feedback("result-feedback", progress("대여처와 이동시간을 확인하고 있어요"));
    $("#planner").setAttribute("aria-busy", "true");
    try {
      const reply = await api("/api/chat", { method: "POST", body: { session_id: state.chat?.session_id, ...payload } });
      recordChat(reply, label, updateConditions);
      if (clearInput) composer.reset();
      if (routeVersion === state.routeVersion && matchMedia("(max-width:1099px)").matches) {
        results.scrollIntoView({ block: "start" });
      }
    } finally {
      $("#planner").removeAttribute("aria-busy");
    }
  }, "result-feedback");
}

function screen(name) {
  for (const element of document.querySelectorAll(".screen")) element.classList.toggle("on", element.id === name);
  const nav = name === "planner" ? "/" : name.startsWith("plan") ? "/plans" : name === "calendar" ? "/calendar" : "/logs";
  for (const element of document.querySelectorAll("nav a[data-route]")) {
    const active = element.getAttribute("href") === nav;
    element.classList.toggle("on", active);
    if (active) element.setAttribute("aria-current", "page");
    else element.removeAttribute("aria-current");
  }
}

async function route(path = location.pathname + location.search, next = undefined, push = true) {
  if (push && path !== location.pathname + location.search) history.pushState({}, "", path);
  const version = ++state.routeVersion;
  scrollTo(0, 0);
  const [group, id] = collection();
  if (!group) {
    screen("planner");
    return;
  }
  const name = id ? group.slice(0, -1) : group;
  screen(name);
  const target = document.getElementById(name);
  if (!target) return;
  target.innerHTML = `<div class="page">${progress("불러오고 있어요")}</div>`;
  try {
    if (name === "calendar") {
      const [previous, ...days] = calendarWeek();
      const end = days.pop();
      const range = new URLSearchParams({ start_at: local(days[0], "00:00"), end_at: local(end, "00:00") });
      const loaded = await api("/api/calendar?" + range);
      if (version === state.routeVersion) {
        target.innerHTML = calendarView(loaded.items, days, previous, end, koreaToday, loaded.source);
      }
      return;
    }
    const loaded = next || await api("/api" + location.pathname);
    if (version !== state.routeVersion) return;
    if (name === "plans") {
      state.plans = loaded.items;
      target.innerHTML = plansView(state.plans, state.filter);
    } else if (name === "plan") {
      state.plan = loaded.plan;
      target.innerHTML = planView(loaded.plan, loaded.overlap_warnings || [], loaded.toast || "");
    } else {
      target.innerHTML = name === "logs" ? logsView(loaded.items) : logView(loaded);
    }
  } catch (error) {
    if (version !== state.routeVersion) return;
    const title = error.status === 404 ? "항목을 찾을 수 없습니다" : "불러오지 못했습니다";
    target.innerHTML = loadError(title, error.message, id ? "/" + group : null);
  }
}

function editPlan(body, toast) {
  const planId = pathId(state.plan.plan_id);
  const version = state.routeVersion;
  return busy(async () => {
    const changed = await api("/api/plans/" + planId, { method: "PATCH", body });
    if (state.routeVersion === version) {
      state.plan = changed.plan;
      $("#plan").innerHTML = planView(changed.plan, changed.overlap_warnings, toast);
    }
  }, "plan-feedback");
}

function confirmDelete(kind) {
  $("#delete-title").textContent = kind === "plan" ? "이 계획을 삭제할까요?" : "이 실행 기록을 삭제할까요?";
  $("#delete-copy").textContent = kind === "plan" ? "이 방문 계획을 삭제합니다." : "이 세션의 실행 기록을 삭제합니다.";
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) => dialog.addEventListener("close", () => resolve(dialog.returnValue === "delete"), { once: true }));
}

async function remove(kind) {
  const [group, id] = collection();
  const source = kind === "plan" ? "plan-feedback" : "log-feedback";
  if (!id || !(await confirmDelete(kind))) return;
  await busy(async () => {
    await api("/api/" + group + "/" + id, { method: "DELETE" });
    await route("/" + group);
  }, source);
}

plannerForm.addEventListener("submit", (event) => {
  event.preventDefault();
  try {
    const context = formConditions();
    sendChat({ request_context: context }, context.origin_query + "에서 출발하는 계획을 찾아 주세요.", false);
  } catch (error) {
    feedback("result-feedback", errorView(error.message));
  }
});

composer.addEventListener("submit", (event) => {
  event.preventDefault();
  const message = composer.elements.message.value.trim();
  if (message) sendChat({ message }, message, true, true);
});

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (!["schedule-form", "confirmation-form", "return-form"].includes(form.id)) return;
  event.preventDefault();
  const data = new FormData(form);
  if (form.id === "schedule-form") {
    editPlan({
      pickup_date: data.get("pickup_date"), requested_pickup_at: local(data.get("pickup_date"), data.get("pickup_time")),
      collector_alias: data.get("collector_alias").trim() || null,
    }, "변경한 일정을 저장했습니다");
  } else if (form.id === "confirmation-form") {
    const confirmation = Object.fromEntries(["stock_status", "proxy_status", "booking_status"].map((key) => [key, data.get(key)]));
    confirmation.source = data.get("source").trim() || null;
    confirmation.visit_unavailable = data.has("visit_unavailable");
    confirmation.confirmed_pickup_at = local(state.plan.pickup_date, data.get("confirmed_time"));
    editPlan({
      agency_confirmation: confirmation, plan_status: data.has("confirmed") ? "confirmed" : "draft",
    }, "기관 확인 결과를 저장했습니다");
  } else {
    editPlan({ confirmed_return_date: data.get("confirmed_return_date") || null }, "반납일을 저장했습니다");
  }
});

document.addEventListener("click", async (event) => {
  const link = event.target.closest("a[data-route]");
  if (link && !(event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) && event.button === 0) {
    event.preventDefault();
    await route(link.pathname + link.search);
    return;
  }
  const button = event.target.closest("button");
  if (!button || button.disabled || state.busy) return;
  const data = button.dataset;
  if (data.item) {
    activateItem(data.item);
    $("#origin").focus();
  } else if (data.period) {
    activatePeriod(data.period);
  } else if (button.id === "new-chat") {
    state.chat = null;
    state.messages = [];
    state.selected = null;
    state.showAll = false;
    plannerForm.reset();
    composer.reset();
    activateItem(null);
    activatePeriod("days");
    drawMessages();
    drawResults();
    $("#message").focus();
  } else if (data.origin) {
    sendChat({ request_context: { origin_place_id: data.origin } }, button.querySelector("b").textContent, true);
  } else if (data.candidate) {
    state.selected = data.candidate;
    drawResults();
    [...results.querySelectorAll("[data-candidate]")].find((node) => node.dataset.candidate === state.selected)?.focus();
  } else if (data.action === "toggle-candidates") {
    state.showAll = !state.showAll;
    drawResults();
    $("[data-action='toggle-candidates']")?.focus({ preventScroll: true });
  } else if (data.save) {
    const version = state.routeVersion;
    await busy(async () => {
      const saved = await api("/api/plans", { method: "POST", body: {
        session_id: state.chat.session_id, run_id: state.chat.run_id, proposal_id: data.save,
      } });
      if (version === state.routeVersion) {
        await route("/plans/" + pathId(saved.plan.plan_id), { ...saved, toast: "방문안을 임시 저장했습니다" });
      }
    }, "result-feedback");
  } else if (data.replan) {
    sendChat({ message: data.replan }, data.replan, true);
  } else if (data.filter) {
    state.filter = data.filter;
    $("#plans").innerHTML = plansView(state.plans, state.filter);
    $("#plans").querySelector("[data-filter='" + state.filter + "']")?.focus();
  } else if (data.status) {
    editPlan({ plan_status: data.status }, data.status === "returned" ? "반납 완료를 기록했습니다" : "수령 완료를 기록했습니다");
  } else if (data.copy) {
    try {
      await navigator.clipboard.writeText(data.copy);
      button.textContent = "복사됨";
    } catch {
      button.textContent = "복사 실패";
    }
  } else if (data.action === "replan") {
    const plan = state.plan;
    const version = state.routeVersion;
    await busy(async () => {
      feedback("plan-feedback", progress("다른 대여처를 찾고 있어요"));
      const reply = await api("/api/chat", { method: "POST", body: {
        session_id: plan.session_id, plan_id: plan.plan_id, action: "replan_from_plan",
      } });
      if (!reply.visit_proposals.length && reply.status === "partial_failure") {
        throw new Error(reply.issues[0]?.message || reply.answer);
      }
      if (state.chat?.session_id !== plan.session_id) state.messages = [];
      recordChat(reply, "대안 다시 찾기", true);
      if (version === state.routeVersion) await route("/");
    }, "plan-feedback");
  } else if (data.action === "register-calendar") {
    const plan = state.plan;
    const version = state.routeVersion;
    await busy(async () => {
      await api("/api/calendar", { method: "POST", body: { plan_id: plan.plan_id } });
      if (version === state.routeVersion) {
        feedback("calendar-feedback", notice("ok", "내 일정에 반영했습니다"));
        $("#calendar-feedback")?.focus({ preventScroll: true });
      }
    }, "calendar-feedback");
  } else if (data.action === "delete-plan") {
    await remove("plan");
  } else if (data.action === "delete-log") {
    await remove("log");
  } else if (data.action === "retry-page") {
    await route();
  } else if (data.action === "focus-conditions" || data.action === "focus-date") {
    const field = plannerForm.hidden ? $("#message") : data.action === "focus-date" ? $("#pickup-date") : $("#origin");
    field.scrollIntoView({ block: "center" });
    field.focus();
  }
});

window.addEventListener("popstate", () => route(location.pathname, undefined, false));
route(location.pathname, undefined, false);
api("/health").then((status) => {
  const badge = $("#connection");
  if (status.data_mode === "demo" || !status.eshare_enabled) {
    badge.textContent = status.data_mode === "demo" ? "데모 데이터" : "공유누리 데모 데이터";
    badge.hidden = false;
  }
}).catch(() => {
  $("#connection").textContent = "연결 확인 필요";
  $("#connection").hidden = false;
});

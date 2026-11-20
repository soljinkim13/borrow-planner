const labels = {
  manual_wheelchair: "수동 휠체어", electric_drill: "전동드릴",
  self: "본인", family: "가족 보호자", care_worker: "생활지원사", other: "그 외",
  item_type: "품목", origin_query: "출발지", pickup_windows: "수령 가능 시간", needed_by: "필요한 시각",
  borrow_days: "대여 기간", needed_until: "사용 종료일", resident_district: "이용자 거주 지역",
  collector_role: "수령 담당자", eligibility_context: "생활권", origin_place_id: "출발지 선택",
};
const states = {
  matched: ["ok", "조건 충족"], needs_confirmation: ["warn", "확인 필요"], excluded: ["off", "제외"],
  draft: ["neutral", "임시 저장"], confirmed: ["ok", "기관 확인 완료"], picked_up: ["accent", "대여 중"], returned: ["off", "반납 완료"],
  proposed: ["ok", "방문안 제시"], answered: ["ok", "응답 완료"], needs_input: ["warn", "추가 입력 필요"],
  no_candidates: ["off", "방문안 없음"], partial_failure: ["warn", "일부 조회 실패"],
  ok: ["ok", "성공"], error: ["danger", "실패"], warning: ["warn", "확인 필요"],
};
const confirmation = {
  stock_status: { unknown: "미확인", available: "재고 있음", unavailable: "품절" },
  proxy_status: { unknown: "미확인", allowed: "가능", denied: "불가", not_required: "해당 없음" },
  booking_status: { unknown: "미확인", not_required: "예약 불필요", submitted: "예약 신청 중", approved: "예약 승인", rejected: "예약 거절" },
};
const stageLabels = { analysis: "요청 분석", planning: "계획", execution: "조회", judgment: "조건 판단", response: "응답" };
const koreaDate = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", weekday: "short" });
const koreaTime = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (symbol) => entities[symbol]);
export const clock = (value) => value ? koreaTime.format(new Date(value)) : "—";
const day = (value) => value ? koreaDate.format(new Date(value.length === 10 ? value + "T12:00:00+09:00" : value)) : "미확인";
const show = (key) => labels[key] || key || "미확인";
const safeText = (key) => esc(show(key));
const art = (type) => type === "electric_drill" ? "/assets/drill.svg" : "/assets/wheelchair.svg";
const pill = (key) => {
  const [color, text] = states[key] || ["neutral", key];
  return `<span class="pill p-${color}">${esc(text)}</span>`;
};
const statusTone = (value) => ["unavailable", "denied", "rejected"].includes(value) ? "danger" :
  ["available", "allowed", "approved"].includes(value) ? "ok" : "warn";
const confirmationPill = (key, value) => `<span class="pill p-${statusTone(value)}">${esc(confirmation[key][value])}</span>`;
const section = (content) => `<div class="page">${content}</div>`;
const back = (href, label) => `<a class="back" href="${href}" data-route>← ${label}</a>`;
const errorView = (message) => notice("danger", "요청을 처리하지 못했습니다", message);
export { errorView };

function safeUrl(value) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? esc(url.href) : "";
  } catch {
    return "";
  }
}

function link(value, label, cls = "btn") {
  const href = safeUrl(value);
  return href ? `<a class="${cls}" href="${href}" target="_blank" rel="noopener noreferrer">${label} ↗</a>` : "";
}

function sources(item, demo = false) {
  if (demo) return "";
  const digits = item.phone?.replace(/[^0-9+]/g, "");
  return [
    link(item.map_url, "카카오맵"),
    link(item.directions_url, "자동차 길찾기"),
    link(item.public_status_url, "구청 대여 현황"),
    link(item.booking_url, "공식 예약 페이지"),
    !item.public_status_url && !item.booking_url ? link(item.source_url, "기관 안내") : "",
    digits ? `<a class="btn" href="tel:${esc(digits)}">기관에 전화</a>
      <span class="phone">${esc(item.phone)} <button type="button" class="btn sm ghost" data-copy="${esc(item.phone)}">복사</button></span>` : "",
  ].join("");
}

function tags(values) {
  return values.filter(Boolean).map((value) => `<span class="tag">${esc(value)}</span>`).join("");
}

export function notice(tone, title, description = "") {
  return `<div class="notice n-${tone}" role="${tone === "danger" ? "alert" : "status"}"><div class="grow">
    <b>${esc(title)}</b>${description ? `<span>${esc(description)}</span>` : ""}
  </div></div>`;
}

export function progress(text) {
  return `<div class="progress" role="status"><span class="spin" aria-hidden="true"></span>${esc(text)}</div>`;
}

export function empty(illustration, title, detail) {
  return `<div class="empty"><img src="/assets/${illustration}.svg" alt=""><h2>${esc(title)}</h2><p>${esc(detail)}</p></div>`;
}

function timeline(visit) {
  return `<div class="timeline">
    <div><span class="small">출발</span><b>${clock(visit.depart_at)}</b></div>
    <div><span class="small">도착 <span class="drive">${esc(visit.drive_minutes)}분</span></span><b>${clock(visit.arrive_at)}</b></div>
    <div><span class="small">수령 종료</span><b>${clock(visit.pickup_end_at)}</b></div>
  </div>`;
}

function bullets(items) {
  return items?.length ? `<ul class="reasons">${items.map((item) => `<li>${esc(item)}</li>`).join("")}</ul>` : "";
}

function traceTable(events) {
  if (!events.length) return '<p class="small trace-empty">표시할 실행 단계가 없습니다.</p>';
  return `<div class="trace-wrap"><table>
    <thead><tr><th scope="col">순서</th><th scope="col">단계</th><th scope="col">결과</th><th scope="col">내용</th><th scope="col">시간</th></tr></thead>
    <tbody>${events.map((event) => `<tr class="${event.event_type === "replan" ? "replan" : ""}">
      <td>${esc(event.sequence)}</td><td>${esc(stageLabels[event.stage] || event.stage)}</td>
      <td>${event.event_type === "replan" ? '<span class="pill p-warn">재계획</span>' : pill(event.status)}</td>
      <td>${event.tool_name ? `<code>${esc(event.tool_name)}</code> ` : ""}${esc(event.message)}</td>
      <td class="num">${event.duration_ms == null ? "—" : esc(event.duration_ms) + " ms"}</td>
    </tr>`).join("")}</tbody>
  </table></div>`;
}

export function resultView(result, selectedId, showAll) {
  const { status, candidates, visit_proposals: proposals, issues, missing_fields: missing, origin_options: origins } = result;
  const condition = result.conditions;
  const isDemo = result.data_mode === "demo";
  const originQuery = condition.origin_query?.trim();
  const originMap = originQuery ? link("https://map.kakao.com/link/search/" + encodeURIComponent(originQuery), "출발지 지도 검색", "btn sm") : "";
  const windows = condition.pickup_windows ?? [];
  const window = windows[0];
  const heading = `<div class="head"><h2>후보 비교</h2>${tags([
    condition.item_type ? show(condition.item_type) : null,
    window ? `${day(window.start_at)} ${clock(window.start_at)}–${clock(window.end_at)}` : null,
    condition.max_drive_min ? `편도 ${condition.max_drive_min}분 이내` : null,
    condition.borrow_days ? `${condition.borrow_days}일` : null,
  ])}<button type="button" class="btn sm push" data-action="focus-conditions">조건 변경</button>${originMap}</div>`;
  const messages = issues.length ? notice("warn", "확인이 필요한 정보가 있습니다",
    [...new Set(issues.map((issue) => issue.message))].join(" ")) : "";
  const placeSelection = origins?.length ? `<div class="card"><h2>출발지 선택</h2><div class="stack">${origins.map((origin) =>
    `<button type="button" class="btn origin-option" data-origin="${esc(origin.place_id)}"><b>${esc(origin.name)}</b><small>${esc(origin.address)}</small></button>`).join("")}</div></div>` : "";
  const active = candidates.filter((candidate) => candidate.match_status !== "excluded");
  const excluded = candidates.filter((candidate) => candidate.match_status === "excluded");
  const ordered = [];
  for (const proposal of proposals) {
    const candidate = active.find((item) => item.candidate_id === proposal.candidate_id);
    if (candidate) ordered.push({ candidate, proposal });
  }
  ordered.push(...active.filter((candidate) => !proposals.some((proposal) => proposal.candidate_id === candidate.candidate_id))
    .map((candidate) => ({ candidate, proposal: null })));
  ordered.sort((a, b) => Number(!a.proposal) - Number(!b.proposal)
    || Number(a.candidate.rental_data_mode === "demo") - Number(b.candidate.rental_data_mode === "demo"));
  const selected = ordered.find(({ candidate }) => candidate.candidate_id === selectedId) ?? ordered[0];
  const preview = ordered.slice(0, 4);
  if (selected && !preview.includes(selected)) preview[preview.length - 1] = selected;
  const shown = showAll ? ordered : preview;
  const table = ordered.length ? `<div class="wrap" id="candidate-list"><table class="cands"><thead><tr>${[
    "기관", "판단", "출발", "도착", "수령 종료", "편도", "방문안",
  ].map((name) => `<th scope="col">${name}</th>`).join("")}</tr></thead><tbody>
  ${shown.map(({ candidate, proposal }) => `<tr class="row ${candidate.candidate_id === selected?.candidate.candidate_id ? "sel" : ""}">
    <td><button type="button" class="candidate-link" data-candidate="${esc(candidate.candidate_id)}"
    aria-pressed="${candidate.candidate_id === selected?.candidate.candidate_id}" aria-controls="candidate-detail">${esc(candidate.agency_name)}</button>
    <div class="small">${esc(candidate.address)}${candidate.rental_data_mode === "demo" ? " · 데모 대여처" : ""}</div></td><td>${pill(candidate.match_status)}</td>
    <td class="num" data-l="출발">${clock(proposal?.depart_at)}${proposal?.calendar_adjusted ? '<small class="adjusted">일정 조정</small>' : ""}</td>
    <td class="num" data-l="도착">${clock(proposal?.arrive_at)}</td>
    <td class="num" data-l="수령 종료">${clock(proposal?.pickup_end_at)}</td>
    <td class="num" data-l="편도">${proposal ? esc(proposal.drive_minutes) + "분" : "—"}</td>
    <td>${proposal ? `<button type="button" class="btn sm" data-save="${esc(proposal.proposal_id)}" aria-label="${esc(candidate.agency_name)} 방문안 저장">저장</button>` : ""}</td>
  </tr>`).join("")}</tbody></table></div>` : "";
  const detail = selected ? candidateView(selected.candidate, selected.proposal, isDemo || selected.candidate.rental_data_mode === "demo") : "";
  const expand = ordered.length > 4 ? `<button type="button" class="btn sm" data-action="toggle-candidates"
    aria-controls="candidate-list" aria-expanded="${showAll}">${showAll ? "후보 접기" : `후보 ${ordered.length}곳 모두 보기`}</button>` : "";
  const excludedView = excluded.length ? `<details class="excl"><summary>제외한 후보 ${excluded.length}곳</summary>
    ${bullets(excluded.map((candidate) => `${candidate.agency_name} · ${candidate.reasons.join(" · ")}`))}</details>` : "";
  const replan = result.replan_options.map((option) => `<button type="button" class="btn" data-replan="${esc(option.message)}">${esc(option.label)}</button>`).join("");
  return `${heading}<div id="result-feedback">${messages}</div><div class="answer">${esc(result.answer)}</div>
    ${missing.length ? `<div class="chips missing-fields">${tags(missing.map(show))}</div>` : ""}
    ${placeSelection}
    ${table}${expand ? `<div class="candidate-expand">${expand}</div>` : ""}${detail}${excludedView}
    ${status === "no_candidates" || replan ? `<div class="acts"><button class="btn" type="button" data-action="focus-date">다른 날짜 입력</button>${replan}</div>` : ""}
    <details class="trace"><summary>실행 과정 · ${result.trace.length}개 이벤트</summary>${traceTable(result.trace)}
      <p class="trace-empty"><a href="/logs/${encodeURIComponent(result.session_id)}" data-route>세션 전체 기록 보기 →</a></p></details>`;
}

function candidateView(candidate, proposal, demo) {
  return `<article class="card detail" id="candidate-detail">
    <div class="d-head"><img class="thumb" src="${art(candidate.item_type)}" alt=""><div><h3>${esc(candidate.agency_name)}</h3>
      <div class="small">${esc(candidate.address)}${demo ? " · 데모 대여처" : ""}</div></div>${pill(candidate.match_status)}</div>
    ${proposal ? `<p class="small">${day(proposal.pickup_date)}${proposal.calendar_adjusted ? " · 기존 일정을 피한 출발 시각" : ""}</p>${timeline(proposal)}` : ""}
    ${proposal?.booking_deadline_at ? `<p class="small">예약 마감 ${day(proposal.booking_deadline_at)} ${clock(proposal.booking_deadline_at)}</p>` : ""}
    ${proposal?.estimated_return_date ? `<p class="small">예상 반납일 ${day(proposal.estimated_return_date)}</p>` : ""}
    ${candidate.reasons.length ? '<p class="label">판단 근거</p>' + bullets(candidate.reasons) : ""}
    ${candidate.confirmation_items.length ? `<p class="small">확인할 항목 · ${esc(candidate.confirmation_items.join(" · "))}</p>` : ""}
    <p class="src">${candidate.source_as_of ? `자료 기준일 ${esc(candidate.source_as_of)} · ` : ""}조회 ${day(candidate.queried_at)} ${clock(candidate.queried_at)} ${demo ? "" : link(candidate.source_url, "출처", "")}</p>
    <div class="acts">${proposal ? `<button type="button" class="btn pri" data-save="${esc(proposal.proposal_id)}">이 방문안 저장</button>` : ""}${sources(candidate, demo)}</div>
  </article>`;
}

const filters = [
  ["all", "전체", () => true],
  ["before", "수령 전", (plan) => ["draft", "confirmed"].includes(plan.plan_status)],
  ["borrowed", "대여 중", (plan) => plan.plan_status === "picked_up"],
  ["returned", "반납 완료", (plan) => plan.plan_status === "returned"],
];

export function plansView(items, filter) {
  const current = filters.find(([key]) => key === filter) ?? filters[0];
  const matching = items.filter(current[2]);
  const reminders = items.filter((plan) => plan.return_reminder_due).map((plan) => `<div class="notice n-info"><div class="grow">
    <b>${esc(plan.agency_name)} · ${safeText(plan.item_type)}</b>반납 기한 ${day(plan.confirmed_return_date)}</div>
    <a class="btn sm" href="/plans/${encodeURIComponent(plan.plan_id)}" data-route>계획 열기</a></div>`).join("");
  return section(`<div class="page-head"><h1>내 계획</h1><a class="btn pri push" href="/" data-route>대여 계획 만들기</a></div>${reminders}
    <div class="filters" role="group" aria-label="진행 상태">${filters.map(([key, label, matches]) =>
      `<button type="button" data-filter="${key}" aria-pressed="${key === filter}" class="${key === filter ? "on" : ""}">${label} ${items.filter(matches).length}</button>`).join("")}</div>
    ${matching.length ? `<div class="list">${matching.map((plan) => `<a class="lrow" href="/plans/${encodeURIComponent(plan.plan_id)}" data-route>
      <img src="${art(plan.item_type)}" alt=""><div><div class="t">${esc(plan.agency_name)}</div><div class="small">${safeText(plan.item_type)}${plan.rental_data_mode === "demo" ? " · 데모 대여처" : ""}</div></div>
      <div><div class="small">수령</div>${day(plan.pickup_date)} ${clock(plan.arrive_at)}</div>
      <div class="chips">${pill(plan.plan_status)}${plan.agency_confirmation.booking_status !== "unknown" ? confirmationPill("booking_status", plan.agency_confirmation.booking_status) : ""}</div>
      <div><div class="small">반납일</div>${day(plan.confirmed_return_date)}</div><span class="chev">›</span></a>`).join("")}</div>` :
      empty("calendar", items.length ? "이 상태의 계획이 없습니다" : "저장한 계획이 없습니다", items.length ? "다른 진행 상태를 확인해 보세요." : "후보를 비교하고 방문안을 저장하면 여기에 모여요.")}`);
}

export function calendarView(items, dates, previous, next, today, source) {
  const row = (event, start, end) => {
    const timing = `${Date.parse(event.start_at) < start ? "이전부터" : clock(event.start_at)}–${Date.parse(event.end_at) > end ? "다음 날까지" : Date.parse(event.end_at) === end ? "24:00" : clock(event.end_at)}`;
    const visit = event.plan_id ? `<a href="/plans/${encodeURIComponent(event.plan_id)}" data-route>계획 열기 <span aria-hidden="true">›</span></a>` : "";
    return `<li class="agenda-event ${visit ? "agenda-visit" : ""}"><span class="agenda-time">${timing}</span>
      <strong>${esc(event.title)}</strong>${visit}</li>`;
  };
  return section(`<div class="page-head"><h1>내 일정</h1><a class="btn push" href="/plans" data-route>저장한 계획 보기</a></div>
    <p class="agenda-copy">저장한 방문을 일정에 추가하면, 다음 방문안을 찾을 때 아래 일정과 겹치는 시간을 피합니다.</p>
    <section class="agenda" aria-label="주간 일정">
      <header class="agenda-head"><div><h2>${day(dates[0])} – ${day(dates.at(-1))}</h2><span class="small">${esc(source)} · 한국 시간</span></div>
        <div class="acts" aria-label="주 선택"><a class="btn sm" href="/calendar?week=${previous}" data-route>이전 주</a>
          <a class="btn sm" href="/calendar" data-route>이번 주</a><a class="btn sm" href="/calendar?week=${next}" data-route>다음 주</a></div></header>
      ${dates.map((date) => {
        const start = Date.parse(date + "T00:00:00+09:00");
        const end = start + 86400000;
        const matching = items.filter((event) => Date.parse(event.start_at) < end && start < Date.parse(event.end_at));
        return `<div class="agenda-day ${date === today ? "agenda-today" : ""}"><h3><time datetime="${date}">${day(date)}</time>${date === today ? '<span class="small">오늘</span>' : ""}</h3>
          ${matching.length ? `<ul>${matching.map((event) => row(event, start, end)).join("")}</ul>` : '<p class="small">일정 없음</p>'}</div>`;
      }).join("")}
    </section>`);
}

function selectField(field, label, value) {
  return `<div class="field"><label for="${field}">${label}</label><select id="${field}" name="${field}">${Object.entries(confirmation[field])
    .map(([key, text]) => `<option value="${key}" ${value === key ? "selected" : ""}>${text}</option>`).join("")}</select></div>`;
}

export function planView(plan, warnings, savedMessage) {
  const agency = plan.agency_confirmation;
  const canChange = ["draft", "confirmed"].includes(plan.plan_status);
  const canReplan = canChange && (agency.stock_status === "unavailable" || agency.proxy_status === "denied" ||
    agency.booking_status === "rejected" || agency.visit_unavailable);
  const canReceive = plan.plan_status === "confirmed";
  const canReturn = plan.plan_status === "picked_up";
  return `<div class="page plan-page">${back("/plans", "내 계획")}
    <div id="plan-feedback">${savedMessage ? notice("ok", savedMessage) : ""}
    ${warnings.length ? notice("warn", "일정이 겹칩니다", warnings.map((entry) => `${entry.agency_name} ${clock(entry.depart_at)}–${clock(entry.pickup_end_at)}`).join(" · ")) : ""}</div>
    <div class="hero"><img src="${art(plan.item_type)}" alt=""><div><h1>${esc(plan.agency_name)}</h1>
      <p>${safeText(plan.item_type)} · ${esc(plan.agency_address || "기관 주소 미확인")}${plan.rental_data_mode === "demo" ? " · 데모 대여처" : ""}</p>
      <div class="chips">${pill(plan.plan_status)}${confirmationPill("stock_status", agency.stock_status)}${confirmationPill("booking_status", agency.booking_status)}</div></div></div>
    <div class="cols"><div class="stack">
      <section class="card"><h2>수령 일정</h2><div class="small">${day(plan.pickup_date)}</div>${timeline(plan)}
        <div class="calendar-actions"><div class="acts">
          ${canChange && Date.parse(plan.pickup_end_at) > Date.now() ? '<button type="button" class="btn pri" data-action="register-calendar">내 일정에 반영</button>' : ""}
          <a class="btn" href="/calendar?week=${esc(plan.pickup_date)}" data-route>해당 주 일정 보기</a></div>
          <div id="calendar-feedback" tabindex="-1" role="status"></div>
        </div>
        <dl class="facts"><div><dt>수령 담당자</dt><dd>${esc(plan.collector_alias || show(plan.collector_role))}</dd></div>
          <div><dt>확정 수령 시각</dt><dd>${clock(agency.confirmed_pickup_at)}</dd></div></dl>
        ${canChange ? `<details class="form-option"><summary>일정 변경</summary><form id="schedule-form">
            <div class="grid2"><div class="field"><label for="edit-date">수령일</label><input type="date" id="edit-date" name="pickup_date" value="${esc(plan.pickup_date)}" required></div>
            <div class="field"><label for="edit-time">기관 도착 시각</label><input type="time" id="edit-time" name="pickup_time" value="${clock(plan.arrive_at)}" required></div></div>
            <div class="field"><label for="edit-collector">수령 담당자 이름 (선택)</label><input id="edit-collector" name="collector_alias" maxlength="200" value="${esc(plan.collector_alias)}"></div>
            <button type="submit" class="btn">일정 저장</button></form></details>` : ""}
      </section>
      <section class="card"><h2>기관 확인</h2><div class="sgrid">
        ${[["stock_status","재고"],["proxy_status","대리 수령"],["booking_status","예약"]].map(([key,label]) => `<div><small>${label}</small>${confirmationPill(key, agency[key])}</div>`).join("")}</div>
        <div class="linkrow">${sources(plan, plan.data_mode === "demo" || plan.rental_data_mode === "demo")}</div>
        <p class="small">${plan.rental_data_mode === "demo" ? "데모 대여처입니다. 아래에서 확인 결과 기록을 연습할 수 있어요." : "기관에서 확인한 재고·예약·수령 결과를 직접 기록해 주세요."}</p>
      </section>
      ${canChange ? `<section class="card"><h2>확인 기록</h2><form id="confirmation-form">
        <div class="grid3">${selectField("stock_status", "재고", agency.stock_status)}${selectField("proxy_status", "대리 수령", agency.proxy_status)}${selectField("booking_status", "예약", agency.booking_status)}</div>
        <div class="grid2"><div class="field"><label for="confirmed-time">확정 수령 시각</label><input id="confirmed-time" name="confirmed_time" type="time" value="${agency.confirmed_pickup_at ? clock(agency.confirmed_pickup_at) : ""}"></div>
        <div class="field"><label for="confirm-source">정보 출처</label><input id="confirm-source" name="source" maxlength="200" placeholder="예: 기관 전화" value="${esc(agency.source)}"></div></div>
        <div class="confirm-checks">
          <label><input type="checkbox" name="visit_unavailable" ${agency.visit_unavailable ? "checked" : ""}> 방문 불가</label>
          <label><input type="checkbox" name="confirmed" ${plan.plan_status === "confirmed" ? "checked" : ""}> 기관 확인 완료</label>
        </div>
        <div class="acts"><button type="submit" class="btn pri">확인 결과 저장</button></div>
      </form></section>` : ""}
    </div><div class="stack">
      <section class="card"><h2>수령과 반납</h2>
        ${plan.return_reminder_due ? notice("info", "반납 기한을 확인해 주세요", day(plan.confirmed_return_date)) : ""}
        <form id="return-form"><div class="field"><label for="confirmed-return">확정 반납일</label><input type="date" id="confirmed-return" name="confirmed_return_date" min="${esc(plan.pickup_date)}" value="${esc(plan.confirmed_return_date)}"></div>
          <div class="acts"><button type="submit" class="btn sm">반납일 저장</button>
          ${canReceive ? '<button type="button" class="btn pri" data-status="picked_up">수령 완료</button>' : ""}
          ${canReturn ? '<button type="button" class="btn pri" data-status="returned">반납 완료</button>' : ""}</div>
        </form>
      </section>
      ${canChange ? `<section class="card"><h2>대안 탐색</h2><p class="small">${canReplan ? "기존 대여 조건으로 다른 대여처를 찾습니다." : "품절, 예약 거절, 방문 불가 등의 사유를 먼저 기록해 주세요."}</p>
        <button type="button" class="btn ${canReplan ? "pri" : ""}" data-action="replan" ${canReplan ? "" : "disabled"}>대안 다시 찾기</button></section>` : ""}
      <section class="card danger-zone"><h2>계획 삭제</h2><p class="small">실행 기록은 별도로 관리됩니다.</p>
        <button type="button" class="btn danger-line" data-action="delete-plan">계획 삭제</button></section>
    </div></div></div>`;
}

export function logsView(items) {
  return section(`<div class="page-head"><h1>실행 기록</h1></div>
    ${items.length ? `<div class="list">${items.map((log) => `<a class="lrow" href="/logs/${encodeURIComponent(log.session_id)}" data-route>
    <img src="/assets/notebook.svg" alt=""><div class="t">${esc(log.summary)}</div>
    <div><div class="small">시작</div>${day(log.started_at)} ${clock(log.started_at)}</div><div>${pill(log.last_status)}</div>
    <div class="small">실행 ${esc(log.run_count)}회</div><span class="chev">›</span></a>`).join("")}</div>` :
      empty("notebook", "기록된 실행이 없습니다", "대여처를 찾으면 조회 과정이 여기에 기록돼요.")}`);
}

export function logView(log) {
  const runs = new Map();
  for (const event of log.events) {
    if (!runs.has(event.run_id)) runs.set(event.run_id, []);
    runs.get(event.run_id).push(event);
  }
  return section(`${back("/logs", "실행 기록")}<div class="page-head"><h1>${esc(log.session.summary)} 실행 기록</h1>
    <button type="button" class="btn danger-line push" data-action="delete-log">기록 삭제</button></div>
    <div id="log-feedback"></div><p class="small">${day(log.session.started_at)} ${clock(log.session.started_at)} · 실행 ${esc(log.session.run_count)}회</p>
    ${[...runs.values()].map((events, index) => `<details class="run" ${index === 0 ? "open" : ""}><summary>
      요청 ${index + 1} <span class="small">${clock(events[0].timestamp)} · ${events.length}개 이벤트</span></summary>
      ${traceTable(events)}</details>`).join("")}`);
}

export function loadError(title, message, href) {
  return section(`<div class="page-head"><h1>${title}</h1></div>${errorView(message)}<div class="acts">
    <button type="button" class="btn" data-action="retry-page">다시 시도</button>${href ? `<a class="btn" href="${href}" data-route>목록으로 돌아가기</a>` : ""}</div>`);
}

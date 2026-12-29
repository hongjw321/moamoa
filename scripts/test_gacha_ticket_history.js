const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const root = {
  innerHTML: "",
  replaceChildren() { this.innerHTML = ""; }
};
const status = { textContent: "" };
const listeners = {};
const document = {
  getElementById(id) {
    return id === "ticketHistoryList" ? root : id === "ticketHistoryStatus" ? status : null;
  },
  addEventListener(name, callback) {
    (listeners[name] ||= []).push(callback);
  }
};
const dispatch = async name => {
  for (const callback of listeners[name] || []) await callback();
  await new Promise(resolve => setImmediate(resolve));
};
let resolvePending;
const window = {
  MOAMOA_CLOUD: {
    user: { id: "member-a" },
    ready: true,
    getMyGachaTicketHistory: () => new Promise(resolve => { resolvePending = resolve; })
  },
  MOAMOA_CHARACTER_CATALOG: () => [
    { id: "custom_123", name: "달이" }
  ]
};
const context = { window, document, console, Date };
vm.runInNewContext(fs.readFileSync("gacha-ticket-history.js", "utf8"), context);

async function main() {
  assert.match(status.textContent, /불러오고/);
  window.MOAMOA_CLOUD = { user: null, ready: false };
  await dispatch("moamoa:signed-out");
  resolvePending([{ transaction_type: "draw", delta: -1, reference_id: "custom_123", metadata: { character_id: "custom_123" }, created_at: "2026-12-29T10:00:00Z" }]);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(root.innerHTML, "", "signed-out users must not see the previous member's ledger");
  assert.match(status.textContent, /로그인 후/);

  let resolveAccountSwitch;
  window.MOAMOA_CLOUD = {
    user: { id: "member-c" },
    ready: true,
    getMyGachaTicketHistory: () => new Promise(resolve => { resolveAccountSwitch = resolve; })
  };
  await dispatch("moamoa:auth-session");
  window.MOAMOA_CLOUD = { user: { id: "member-d" }, ready: true };
  resolveAccountSwitch([{ transaction_type: "admin_adjustment", delta: 99, metadata: { reason: "다른 회원 내역" } }]);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(root.innerHTML, "", "a response for a previous account must not render after an account switch");

  window.MOAMOA_CLOUD = {
    user: { id: "member-b" },
    ready: true,
    async getMyGachaTicketHistory() {
      return [
        { transaction_type: "purchase", delta: 5, metadata: { package_name: "5장 상품", ticket_count: 5, amount_krw: 4500 }, created_at: "2026-12-29T10:00:00Z" },
        { transaction_type: "draw", delta: -1, reference_id: "custom_123", metadata: { character_id: "custom_123" }, created_at: "2026-12-29T10:01:00Z" },
        { transaction_type: "admin_adjustment", delta: 2, metadata: { reason: "이벤트 보상" }, created_at: "2026-12-29T10:02:00Z" }
      ];
    }
  };
  await dispatch("moamoa:cloud-ready");
  assert.match(root.innerHTML, /5장 상품 · 5장 · ₩ 4,500/);
  assert.match(root.innerHTML, /달이 뽑기/);
  assert.match(root.innerHTML, /이벤트 보상/);
  assert.doesNotMatch(root.innerHTML, /custom_123/, "internal character IDs must not be shown");
  assert.match(status.textContent, /최근 3건/);
  console.log("Gacha ticket history tests passed.");
}
main().catch(error => { console.error(error); process.exitCode = 1; });

const authTabs = Array.from(document.querySelectorAll("[data-auth-tab]"));
const authPanels = Array.from(document.querySelectorAll("[data-auth-panel]"));
const alreadyLoggedBox = document.querySelector("#alreadyLoggedBox");
const alreadyLoggedText = document.querySelector("#alreadyLoggedText");
const goWorkspaceBtn = document.querySelector("#goWorkspaceBtn");
const authFormsWrap = document.querySelector("#authFormsWrap");
const portalLoginForm = document.querySelector("#portalLoginForm");
const portalRegisterForm = document.querySelector("#portalRegisterForm");
const portalLoginMsg = document.querySelector("#portalLoginMsg");
const portalRegisterMsg = document.querySelector("#portalRegisterMsg");

function safeNextUrl() {
    const raw = new URLSearchParams(window.location.search).get("next") || "";
    if (!raw || raw.startsWith("//") || /^[a-z]+:/i.test(raw)) {
        return "";
    }
    return raw;
}

function setMsg(el, text, isError = false) {
    el.textContent = text;
    el.classList.toggle("error", isError);
}

function switchAuthTab(tabName) {
    authTabs.forEach((btn) => {
        const active = btn.dataset.authTab === tabName;
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-selected", String(active));
    });
    authPanels.forEach((panel) => {
        panel.classList.toggle("hidden", panel.dataset.authPanel !== tabName);
    });
}

authTabs.forEach((btn) => {
    btn.addEventListener("click", () => switchAuthTab(btn.dataset.authTab));
});

const initialTab = new URLSearchParams(window.location.search).get("tab");
if (initialTab === "register") {
    switchAuthTab("register");
}

async function postJson(url, payload) {
    const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(payload),
    });
    const data = await response.json().catch(() => ({ ok: false, message: `请求异常：HTTP ${response.status}` }));
    if (!response.ok || data.ok === false) {
        throw new Error(data.message || "请求失败");
    }
    return data;
}

async function checkCurrentSession() {
    try {
        const response = await fetch("/api/auth/me", { credentials: "same-origin" });
        const data = await response.json();
        if (data.ok && data.user) {
            const target = safeNextUrl() || (data.user.is_admin ? "/admin" : "/materials");
            const name = data.user.is_manager ? data.user.username : (data.user.display_name || data.user.username);
            const roleLabel = data.user.is_manager
                ? "管理人员"
                : (data.user.is_admin ? "内部人员" : (data.user.company ? `投标/拍卖客户 · ${data.user.company}` : "投标/拍卖客户"));
            alreadyLoggedText.textContent = `当前登录账号：${name}（${roleLabel}）`;
            goWorkspaceBtn.href = target;
            goWorkspaceBtn.textContent = data.user.is_admin ? "进入管理后台" : "进入资料下载中心";
            alreadyLoggedBox.classList.remove("hidden");
            authFormsWrap.classList.add("hidden");
        }
    } catch {
        // Ignore session check failure and show login form.
    }
}

document.querySelector("#switchLogoutBtn").addEventListener("click", async () => {
    await postJson("/api/auth/logout", {}).catch(() => {});
    alreadyLoggedBox.classList.add("hidden");
    authFormsWrap.classList.remove("hidden");
    if (typeof window.refreshAuthNav === "function") {
        window.refreshAuthNav();
    }
});

portalLoginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submitBtn = portalLoginForm.querySelector('button[type="submit"]');
    submitBtn.disabled = true;
    setMsg(portalLoginMsg, "正在验证登录，请稍候...");
    try {
        const data = await postJson("/api/auth/login", {
            username: portalLoginForm.elements.username.value.trim(),
            password: portalLoginForm.elements.password.value,
        });
        const nextUrl = safeNextUrl();
        const dest = nextUrl && (!nextUrl.startsWith("/admin") || data.user.is_admin)
            ? nextUrl
            : (data.redirect || (data.user.is_admin ? "/admin" : "/materials"));
        setMsg(portalLoginMsg, "登录成功，正在跳转...");
        window.location.href = dest;
    } catch (error) {
        setMsg(portalLoginMsg, error.message, true);
    } finally {
        submitBtn.disabled = false;
    }
});

portalRegisterForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const company = portalRegisterForm.elements.company.value.trim();
    const displayName = portalRegisterForm.elements.display_name.value.trim();
    const phone = portalRegisterForm.elements.phone.value.trim();
    const password = portalRegisterForm.elements.password.value;
    const confirmPassword = portalRegisterForm.elements.confirm_password.value;
    const website = portalRegisterForm.elements.website.value;

    if (!company || !displayName || !phone || !password) {
        setMsg(portalRegisterMsg, "请完整填写单位名称、姓名、手机号和密码。", true);
        return;
    }
    if (!/^1[3-9]\d{9}$/.test(phone)) {
        setMsg(portalRegisterMsg, "请输入正确的 11 位手机号码。", true);
        return;
    }
    if (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
        setMsg(portalRegisterMsg, "登录密码至少 8 位，并同时包含字母和数字。", true);
        return;
    }
    if (password !== confirmPassword) {
        setMsg(portalRegisterMsg, "两次输入的密码不一致。", true);
        return;
    }

    const submitBtn = portalRegisterForm.querySelector('button[type="submit"]');
    submitBtn.disabled = true;
    setMsg(portalRegisterMsg, "正在提交注册申请...");
    try {
        const data = await postJson("/api/auth/register", {
            company,
            display_name: displayName,
            phone,
            password,
            website,
        });
        portalRegisterForm.reset();
        setMsg(portalRegisterMsg, data.message || "注册申请已提交，请等待管理员审核通过后登录。");
    } catch (error) {
        setMsg(portalRegisterMsg, error.message, true);
    } finally {
        submitBtn.disabled = false;
    }
});

checkCurrentSession();

const portalState = {
    user: null,
    materials: [],
};

const userNameEl = document.querySelector("#portalUserName");
const userMetaEl = document.querySelector("#portalUserMeta");
const adminLinkEl = document.querySelector("#portalAdminLink");
const materialsListEl = document.querySelector("#materialsList");
const materialCountEl = document.querySelector("#materialCount");
const searchInput = document.querySelector("#materialSearch");
const categorySelect = document.querySelector("#materialCategoryFilter");
const pwdCard = document.querySelector("#portalPasswordCard");
const pwdForm = document.querySelector("#portalPasswordForm");
const pwdMsg = document.querySelector("#portalPasswordMsg");

function esc(value) {
    return String(value || "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

function formatBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) {
        return `${n} B`;
    }
    if (n < 1024 * 1024) {
        return `${(n / 1024).toFixed(1)} KB`;
    }
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

function fileBadge(filename) {
    const ext = (String(filename || "").split(".").pop() || "FILE").toUpperCase();
    return ext.slice(0, 6);
}

function formatIsoDate(iso) {
    return String(iso || "").slice(0, 10);
}

function renderMaterials() {
    const keyword = searchInput.value.trim().toLowerCase();
    const category = categorySelect.value;

    const filtered = portalState.materials.filter((item) => {
        if (category && item.category !== category) {
            return false;
        }
        if (keyword) {
            const hay = `${item.title} ${item.project_name} ${item.original_name} ${item.summary} ${item.article_title}`.toLowerCase();
            if (!hay.includes(keyword)) {
                return false;
            }
        }
        return true;
    });

    materialCountEl.textContent = `共 ${filtered.length} 份可下载材料`;

    if (!filtered.length) {
        materialsListEl.innerHTML = '<p class="notice-empty">暂无匹配的响应文件或材料。</p>';
        return;
    }

    materialsListEl.innerHTML = filtered.map((item) => `
        <article class="material-card">
            <div class="material-badge">${esc(fileBadge(item.original_name))}</div>
            <div class="material-info">
                <div class="material-meta-top">
                    <span class="material-cat">${esc(item.category)}</span>
                    ${item.project_name ? `<span class="material-project">项目：${esc(item.project_name)}</span>` : ""}
                    <time>更新于 ${esc(formatIsoDate(item.updated_at))}</time>
                </div>
                <h3>${esc(item.title)}</h3>
                ${item.summary ? `<p class="material-summary">${esc(item.summary)}</p>` : ""}
                <div class="material-file-row">
                    <span>文件名：${esc(item.original_name)}</span>
                    <span>大小：${esc(formatBytes(item.file_size))}</span>
                    ${item.article_id ? `<a class="material-article-link" href="article.html?id=${item.article_id}" target="_blank" rel="noopener">查看对应拍卖公告${item.article_title ? `：${esc(item.article_title)}` : ""}</a>` : ""}
                </div>
            </div>
            <div class="material-action">
                <a class="btn primary" href="/api/materials/${item.id}/download">下载材料</a>
            </div>
        </article>
    `).join("");
}

async function initPortal() {
    const meRes = await fetch("/api/auth/me", { credentials: "same-origin" });
    const meData = await meRes.json();
    if (!meData.ok || !meData.user) {
        window.location.href = `/login?next=${encodeURIComponent("/materials")}`;
        return;
    }

    portalState.user = meData.user;
    const u = meData.user;
    const typeLabel = u.is_admin ? "后台管理人员" : (u.user_type === "internal" ? "内部/合作拍卖人员" : "外部竞买/响应方");
    userNameEl.textContent = `${u.display_name || u.username}（${typeLabel}）`;
    userMetaEl.textContent = [u.company ? `单位：${u.company}` : "", u.phone ? `手机：${u.phone}` : `账号：${u.username}`].filter(Boolean).join(" · ");
    if (u.is_admin) {
        adminLinkEl.classList.remove("hidden");
    }

    const res = await fetch("/api/materials", { credentials: "same-origin" });
    if (res.status === 401) {
        window.location.href = `/login?next=${encodeURIComponent("/materials")}`;
        return;
    }
    const data = await res.json();
    if (!res.ok || data.ok === false) {
        materialsListEl.innerHTML = `<p class="notice-empty">${esc(data.message || "资料加载失败")}</p>`;
        return;
    }
    portalState.materials = data.materials || [];
    renderMaterials();
}

searchInput.addEventListener("input", renderMaterials);
categorySelect.addEventListener("change", renderMaterials);

document.querySelector("#togglePwdBtn").addEventListener("click", () => {
    pwdCard.classList.toggle("hidden");
    pwdMsg.textContent = "";
});

document.querySelector("#cancelPwdBtn").addEventListener("click", () => {
    pwdCard.classList.add("hidden");
    pwdForm.reset();
    pwdMsg.textContent = "";
});

pwdForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const oldPassword = pwdForm.elements.old_password.value;
    const newPassword = pwdForm.elements.new_password.value;
    const confirmPassword = pwdForm.elements.confirm_password.value;
    const minLen = portalState.user?.is_admin ? 10 : 8;

    if (newPassword !== confirmPassword) {
        pwdMsg.textContent = "两次输入的新密码不一致。";
        pwdMsg.classList.add("error");
        return;
    }
    if (newPassword.length < minLen || !/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
        pwdMsg.textContent = `新密码至少 ${minLen} 位，并同时包含字母和数字。`;
        pwdMsg.classList.add("error");
        return;
    }

    try {
        const response = await fetch("/api/auth/password", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: "same-origin",
            body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
        });
        const data = await response.json();
        if (!response.ok || data.ok === false) {
            throw new Error(data.message || "修改失败");
        }
        pwdForm.reset();
        pwdMsg.textContent = "密码已更新，其他设备登录已自动退出。";
        pwdMsg.classList.remove("error");
    } catch (error) {
        pwdMsg.textContent = error.message;
        pwdMsg.classList.add("error");
    }
});

document.querySelector("#portalLogoutBtn").addEventListener("click", async () => {
    await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin", body: "{}" }).catch(() => {});
    window.location.href = "/login";
});

initPortal().catch(() => {
    materialsListEl.innerHTML = '<p class="notice-empty">加载失败，请刷新重试。</p>';
});

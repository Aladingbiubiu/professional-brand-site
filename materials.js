const portalState = {
    user: null,
    materials: [],
    submissions: [],
    auctionArticles: [],
};

const subStatusMap = {
    submitted: "已提交·待审阅",
    approved: "审核合格",
    rejected: "需补充修改",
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
const subForm = document.querySelector("#portalSubmissionForm");
const subMsg = document.querySelector("#portalSubmissionMsg");
const subArticleSelect = document.querySelector("#submissionArticleSelect");
const mySubsListEl = document.querySelector("#mySubmissionsList");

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

function switchPortalTab(tabName) {
    document.querySelectorAll("[data-portal-tab]").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.portalTab === tabName);
    });
    document.querySelectorAll("[data-portal-panel]").forEach((panel) => {
        panel.classList.toggle("hidden", panel.dataset.portalPanel !== tabName);
    });
}

document.querySelectorAll("[data-portal-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchPortalTab(btn.dataset.portalTab));
});

function renderMaterials() {
    const keyword = searchInput.value.trim().toLowerCase();
    const category = categorySelect.value;

    const filtered = portalState.materials.filter((item) => {
        if (category && item.category !== category) {
            return false;
        }
        if (keyword) {
            const linkedTitles = (item.linked_articles || []).map((a) => a.title).join(" ");
            const hay = `${item.title} ${item.project_name} ${item.original_name} ${item.summary} ${linkedTitles}`.toLowerCase();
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

    materialsListEl.innerHTML = filtered.map((item) => {
        const linked = item.linked_articles || [];
        const linksHtml = linked.map((a) =>
            `<a class="material-article-link" href="article.html?id=${a.id}" target="_blank" rel="noopener">${esc(a.title)}</a>`
        ).join("、");
        return `
            <article class="material-card">
                <div class="material-badge">${esc(fileBadge(item.original_name))}</div>
                <div class="material-info">
                    <div class="material-meta-top">
                        <span class="material-cat">${esc(item.category)}</span>
                        ${item.is_common ? '<span class="material-common-tag">全部拍卖公告通用</span>' : ""}
                        ${item.project_name ? `<span class="material-project">项目：${esc(item.project_name)}</span>` : ""}
                        <time>更新于 ${esc(formatIsoDate(item.updated_at))}</time>
                    </div>
                    <h3>${esc(item.title)}</h3>
                    ${item.summary ? `<p class="material-summary">${esc(item.summary)}</p>` : ""}
                    <div class="material-file-row">
                        <span>文件名：${esc(item.original_name)}</span>
                        <span>大小：${esc(formatBytes(item.file_size))}</span>
                        ${linksHtml ? `<span>关联公告：${linksHtml}</span>` : ""}
                    </div>
                </div>
                <div class="material-action">
                    <a class="btn primary" href="/api/materials/${item.id}/download">下载材料</a>
                </div>
            </article>
        `;
    }).join("");
}

function renderMySubmissions() {
    if (!portalState.submissions.length) {
        mySubsListEl.innerHTML = '<p class="notice-empty">暂无已提交的报名材料。</p>';
        return;
    }
    mySubsListEl.innerHTML = portalState.submissions.map((item) => `
        <article class="material-card">
            <div class="material-badge">${esc(fileBadge(item.original_name))}</div>
            <div class="material-info">
                <div class="material-meta-top">
                    <span class="sub-pill ${esc(item.status)}">${subStatusMap[item.status] || item.status}</span>
                    ${item.article_title ? `<span class="material-project">公告：${esc(item.article_title)}</span>` : (item.project_name ? `<span class="material-project">项目：${esc(item.project_name)}</span>` : "")}
                    <time>提交于 ${esc(String(item.created_at || "").replace("T", " ").replace("+00:00", " UTC"))}</time>
                </div>
                <h3>${esc(item.original_name)}</h3>
                ${item.note ? `<p class="material-summary">备注：${esc(item.note)}</p>` : ""}
                ${item.review_note ? `<p class="material-summary" style="color:#9f2f2f;">审阅反馈：${esc(item.review_note)}</p>` : ""}
                <div class="material-file-row">
                    <span>大小：${esc(formatBytes(item.file_size))}</span>
                    ${item.article_id ? `<a class="material-article-link" href="article.html?id=${item.article_id}" target="_blank" rel="noopener">查看对应公告</a>` : ""}
                </div>
            </div>
            <div class="material-action" style="display:flex;gap:8px;flex-wrap:wrap;">
                <a class="btn outline" href="/api/submissions/${item.id}/download">查看下载</a>
                ${item.status !== "approved" ? `<button class="btn outline" type="button" data-del-my-sub="${item.id}">撤回</button>` : ""}
            </div>
        </article>
    `).join("");
}

async function loadMySubmissions() {
    const res = await fetch("/api/submissions", { credentials: "same-origin" });
    if (!res.ok) {
        return;
    }
    const data = await res.json();
    portalState.submissions = data.submissions || [];
    renderMySubmissions();
}

async function loadAuctionOptions() {
    const [aRes, iRes] = await Promise.all([
        fetch("/api/articles?status=published&category=auction&limit=50"),
        fetch("/api/articles?status=published&category=investment&limit=20"),
    ]);
    const aData = aRes.ok ? await aRes.json() : { articles: [] };
    const iData = iRes.ok ? await iRes.json() : { articles: [] };
    portalState.auctionArticles = [...(aData.articles || []), ...(iData.articles || [])];
    subArticleSelect.innerHTML = '<option value="">请选择拍卖公告（或右侧手动填写项目名）</option>' + portalState.auctionArticles.map((a) =>
        `<option value="${a.id}">${esc(a.title)} (${esc(a.published_at || "")})</option>`
    ).join("");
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

    await Promise.all([loadAuctionOptions().catch(() => {}), loadMySubmissions().catch(() => {})]);
    if (window.location.hash === "#upload") {
        switchPortalTab("upload");
    }
}

searchInput.addEventListener("input", renderMaterials);
categorySelect.addEventListener("change", renderMaterials);

subForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const articleId = subForm.elements.article_id.value;
    const projectName = subForm.elements.project_name.value.trim();
    const files = Array.from(subForm.elements.files.files || []);
    if (!articleId && !projectName) {
        subMsg.textContent = "请选择对应的拍卖公告，或在右侧填写项目名称。";
        subMsg.classList.add("error");
        return;
    }
    if (!files.length) {
        subMsg.textContent = "请选择要上传的报名盖章文件。";
        subMsg.classList.add("error");
        return;
    }
    const totalSize = files.reduce((sum, f) => sum + f.size, 0);
    if (totalSize > 20 * 1024 * 1024) {
        subMsg.textContent = "单次上传文件总大小不能超过 20MB，请分批上传。";
        subMsg.classList.add("error");
        return;
    }

    const fd = new FormData();
    if (articleId) {
        fd.append("article_id", articleId);
    }
    fd.append("project_name", projectName);
    fd.append("note", subForm.elements.note.value.trim());
    files.forEach((f) => fd.append("files", f, f.name));

    const submitBtn = subForm.querySelector('button[type="submit"]');
    submitBtn.disabled = true;
    subMsg.textContent = "正在上传报名材料，请稍候...";
    subMsg.classList.remove("error");
    try {
        const res = await fetch("/api/submissions", { method: "POST", credentials: "same-origin", body: fd });
        const data = await res.json();
        if (!res.ok || data.ok === false) {
            throw new Error(data.message || "上传失败");
        }
        subForm.reset();
        subMsg.textContent = data.message || "上传成功。";
        await loadMySubmissions();
    } catch (error) {
        subMsg.textContent = error.message;
        subMsg.classList.add("error");
    } finally {
        submitBtn.disabled = false;
    }
});

document.querySelector("#refreshMySubsBtn").addEventListener("click", loadMySubmissions);

mySubsListEl.addEventListener("click", async (event) => {
    const subId = event.target.dataset.delMySub;
    if (!subId || !confirm("确定撤回并删除这份已提交的材料吗？")) {
        return;
    }
    const res = await fetch(`/api/submissions/${subId}`, { method: "DELETE", credentials: "same-origin" });
    if (res.ok) {
        await loadMySubmissions();
    }
});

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
    window.location.href = "/";
});

initPortal().catch(() => {
    materialsListEl.innerHTML = '<p class="notice-empty">加载失败，请刷新重试。</p>';
});

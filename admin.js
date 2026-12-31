const categoryLabels = {
    auction: "拍卖公告",
    industry: "行业动态",
    investment: "招商信息",
    case: "项目案例",
    law: "法律法规",
    wechat: "公众号文章",
};

const investmentTags = ["房地产", "车辆", "物资设备", "产权", "租赁权", "其他"];

const statusLabels = {
    draft: "草稿",
    published: "已发布",
    archived: "下架",
};

const inquiryStatusLabels = {
    new: "待处理",
    contacted: "已联系",
    closed: "已完成",
};

const paymentStatusLabels = {
    pending: "待核销",
    paid: "已开通",
    rejected: "已驳回",
};

const submissionStatusLabels = {
    submitted: "待审阅",
    approved: "已合格",
    rejected: "需补充",
};

const userStatusLabels = {
    pending: "待审核",
    active: "已通过",
    rejected: "已驳回",
    disabled: "已停用",
};

const userCategoryLabels = {
    manager: "管理人员",
    internal: "内部人员",
    client: "投标/拍卖客户",
};

const userTypeLabels = {
    manager: "管理人员",
    internal: "内部人员",
    external: "投标/拍卖客户",
};

const userRoleLabels = {
    super_admin: "管理人员",
    staff: "内部人员",
    admin: "内部人员",
    editor: "内部人员",
    member: "投标/拍卖客户",
};

const state = {
    currentUser: null,
    soleManager: null,
    staffList: [],
    articles: [],
    inquiries: [],
    materials: [],
    payments: [],
    accessList: [],
    submissions: [],
    members: [],
    downloadLogs: [],
    reports: [],
    reportNextSeq: "001",
    reportCurrentYear: String(new Date().getFullYear()),
    reportPresets: {
        templates: [],
        org: {},
        appraisers: [],
    },
    reportAttachments: {
        site_photos: [],
        client_license: [],
        property_certs: [],
        purchase_contracts: [],
    },
    reportPresetsLoaded: false,
    reportNoCustom: false,
    todoCounts: {
        inquiries: 0,
        payments: 0,
        submissions: 0,
        members: 0,
    },
    currentView: "dashboard",
    selectedMaterialArticleIds: new Set(),
    selectedArticleMaterialIds: new Set(),
};

const IMAGE_UPLOAD_MAX_BYTES = 5 * 1024 * 1024;
const BODY_IMAGE_MAX_WIDTH = 1200;
const COVER_IMAGE_MAX_WIDTH = 1400;
const IMAGE_QUALITY = 0.86;
const NAV_STORAGE_KEY = "zx_admin_collapsed_groups_v1";

const loginView = document.querySelector("#loginView");
const adminView = document.querySelector("#adminView");
const userInfo = document.querySelector("#userInfo");
const viewTitle = document.querySelector("#viewTitle");
const viewHint = document.querySelector("#viewHint");

const panels = {
    dashboard: document.querySelector("#dashboardPanel"),
    articles: document.querySelector("#articlesPanel"),
    editor: document.querySelector("#editorPanel"),
    inquiries: document.querySelector("#inquiriesPanel"),
    materials: document.querySelector("#materialsPanel"),
    payments: document.querySelector("#paymentsPanel"),
    submissions: document.querySelector("#submissionsPanel"),
    members: document.querySelector("#membersPanel"),
    reports: document.querySelector("#reportsPanel"),
    report_editor: document.querySelector("#reportEditorPanel"),
    report_presets: document.querySelector("#reportPresetsPanel"),
    staff: document.querySelector("#staffPanel"),
    wechat_oa: document.querySelector("#wechatOaPanel"),
    settings: document.querySelector("#settingsPanel"),
};

const viewToNavKey = {
    dashboard: "dashboard",
    articles: "articles",
    editor: "articles",
    inquiries: "inquiries",
    materials: "materials",
    payments: "payments",
    submissions: "submissions",
    members: "members",
    reports: "reports",
    report_editor: "reports",
    report_presets: "report_presets",
    staff: "staff",
    wechat_oa: "wechat_oa",
    settings: "settings",
};

const viewToGroup = {
    articles: "website",
    editor: "website",
    inquiries: "website",
    materials: "auction",
    payments: "auction",
    submissions: "auction",
    members: "auction",
    reports: "appraisal",
    report_editor: "appraisal",
    report_presets: "appraisal",
    staff: "system",
    wechat_oa: "system",
    settings: "system",
};

const beijingFormatter = new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
});

function escapeHtml(value) {
    return String(value || "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

function formatDate(value) {
    return (value || "").replaceAll("-", ".");
}

function formatDateTime(value) {
    const raw = String(value || "").trim();
    if (!raw) return "-";
    const parsed = new Date(raw);
    if (!Number.isNaN(parsed.getTime())) {
        return beijingFormatter.format(parsed).replaceAll("/", "-");
    }
    return raw.replace("T", " ").replace("+00:00", "");
}

function showMessage(element, text, isError = false) {
    if (!element) return;
    element.textContent = text;
    element.classList.toggle("error", isError);
}

async function request(path, options = {}) {
    const response = await fetch(path, {
        headers: {
            "Content-Type": "application/json",
            ...(options.headers || {}),
        },
        credentials: "same-origin",
        ...options,
    });
    const contentType = response.headers.get("Content-Type") || "";
    const data = contentType.includes("application/json")
        ? await response.json()
        : { ok: false, message: `接口返回异常：HTTP ${response.status}` };
    if (!response.ok || data.ok === false) {
        throw new Error(data.message || "请求失败");
    }
    return data;
}

// ==================== 侧栏分组折叠与全局待办角标 ====================
function loadCollapsedGroups() {
    try {
        const saved = JSON.parse(localStorage.getItem(NAV_STORAGE_KEY) || "[]");
        return new Set(Array.isArray(saved) ? saved : []);
    } catch (_) {
        return new Set();
    }
}

function saveCollapsedGroups(setObj) {
    try {
        localStorage.setItem(NAV_STORAGE_KEY, JSON.stringify(Array.from(setObj)));
    } catch (_) {}
}

function initSidebarGroups() {
    const collapsed = loadCollapsedGroups();
    document.querySelectorAll(".nav-group[data-nav-group]").forEach((grpEl) => {
        const key = grpEl.dataset.navGroup;
        grpEl.classList.toggle("collapsed", collapsed.has(key));
    });
}

function expandSidebarGroup(groupKey) {
    if (!groupKey) return;
    const grpEl = document.querySelector(`.nav-group[data-nav-group="${groupKey}"]`);
    if (grpEl && grpEl.classList.contains("collapsed")) {
        grpEl.classList.remove("collapsed");
        const collapsed = loadCollapsedGroups();
        collapsed.delete(groupKey);
        saveCollapsedGroups(collapsed);
    }
}

document.querySelectorAll("[data-toggle-group]").forEach((btn) => {
    btn.addEventListener("click", () => {
        const key = btn.dataset.toggleGroup;
        const grpEl = document.querySelector(`.nav-group[data-nav-group="${key}"]`);
        if (!grpEl) return;
        const nextCollapsed = !grpEl.classList.contains("collapsed");
        grpEl.classList.toggle("collapsed", nextCollapsed);
        const collapsed = loadCollapsedGroups();
        if (nextCollapsed) {
            collapsed.add(key);
        } else {
            collapsed.delete(key);
        }
        saveCollapsedGroups(collapsed);
    });
});

function setBadge(selector, count) {
    const el = document.querySelector(selector);
    if (!el) return;
    const n = Number(count) || 0;
    el.textContent = String(n);
    el.classList.toggle("hidden", n <= 0);
}

function syncTodoBadgesAndDashboard() {
    const { inquiries, payments, submissions, members } = state.todoCounts;
    setBadge("#newInquiriesBadge", inquiries);
    setBadge("#pendingPaymentsBadge", payments);
    setBadge("#pendingSubmissionsBadge", submissions);
    setBadge("#pendingUsersBadge", members);

    setBadge("#groupBadgeWebsite", inquiries);
    setBadge("#groupBadgeAuction", payments + submissions + members);

    const map = [
        ["#dashPendingPayments", "#dashCardPayments", payments],
        ["#dashPendingSubmissions", "#dashCardSubmissions", submissions],
        ["#dashPendingMembers", "#dashCardMembers", members],
        ["#dashNewInquiries", "#dashCardInquiries", inquiries],
    ];
    map.forEach(([numSel, cardSel, val]) => {
        const numEl = document.querySelector(numSel);
        const cardEl = document.querySelector(cardSel);
        if (numEl) numEl.textContent = String(val);
        if (cardEl) cardEl.classList.toggle("has-todo", val > 0);
    });
}

// ==================== 通用弹窗控制 ====================
function openModal(modalId) {
    const el = document.getElementById(modalId);
    if (el) {
        el.classList.remove("hidden");
    }
}

function closeModal(modalId) {
    const el = document.getElementById(modalId);
    if (el) {
        el.classList.add("hidden");
    }
}

document.addEventListener("click", (event) => {
    const closeBtn = event.target.closest("[data-close-modal]");
    if (closeBtn) {
        closeModal(closeBtn.dataset.closeModal);
        return;
    }
    if (event.target.classList && event.target.classList.contains("admin-modal")) {
        event.target.classList.add("hidden");
    }
});

document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
        document.querySelectorAll(".admin-modal:not(.hidden)").forEach((m) => m.classList.add("hidden"));
    }
});

// ==================== 页内二级 Tab 切换 ====================
function switchSubTab(attrName, tabValue, panelMap) {
    document.querySelectorAll(`[${attrName}]`).forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute(attrName) === tabValue);
    });
    Object.entries(panelMap).forEach(([key, selector]) => {
        document.querySelector(selector)?.classList.toggle("hidden", key !== tabValue);
    });
}

document.querySelectorAll("[data-pay-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
        switchSubTab("data-pay-tab", btn.dataset.payTab, {
            orders: "#payTabOrders",
            access: "#payTabAccess",
            config: "#payTabConfig",
        });
    });
});

document.querySelectorAll("[data-member-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
        switchSubTab("data-member-tab", btn.dataset.memberTab, {
            users: "#memberTabUsers",
            logs: "#memberTabLogs",
        });
    });
});

document.querySelectorAll("[data-preset-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
        switchSubTab("data-preset-tab", btn.dataset.presetTab, {
            appraisers: "#presetTabAppraisers",
            org: "#presetTabOrg",
        });
    });
});

// ==================== 主视图路由切换 ====================
function switchView(view) {
    if ((view === "staff" || view === "wechat_oa") && !state.currentUser?.is_manager) {
        view = "dashboard";
    }
    state.currentView = view;
    Object.entries(panels).forEach(([name, panel]) => {
        if (panel) {
            panel.classList.toggle("hidden", name !== view);
        }
    });

    const navKey = viewToNavKey[view] || view;
    const activeGroupKey = viewToGroup[view] || "";
    expandSidebarGroup(activeGroupKey);
    document.querySelectorAll(".nav-group[data-nav-group]").forEach((grpEl) => {
        grpEl.classList.toggle("has-active", grpEl.dataset.navGroup === activeGroupKey);
    });
    document.querySelectorAll(".admin-nav [data-view]").forEach((button) => {
        button.classList.toggle("active", button.dataset.view === navKey);
    });

    const titles = {
        dashboard: ["工作台总览", "集中查看待办审核提醒、常用快捷操作与近期业务动态。"],
        articles: ["内容管理", "筛选、搜索、编辑、发布或下架官网公告、动态、招商与案例内容。"],
        editor: ["撰写 / 编辑内容", "设置栏目、收费权限、富文本正文，并可关联已有响应文件。"],
        inquiries: ["客户需求", "查看官网联系表单留言，并跟进更新处理状态。"],
        materials: ["响应文件库", "管理通用竞买模板与项目专属响应文件，支持批量上传和多选关联公告。"],
        payments: ["缴费与授权", "核销竞买人付款凭证、查看已授权名单及维护默认收款信息。"],
        submissions: ["报名材料审阅", "按拍卖公告或项目审阅、打包导出竞买人上传的盖章报名材料。"],
        members: ["投标/拍卖客户", "审核参与投标、拍卖等客户的注册申请，代开客户账号，并查看文件下载留痕日志。"],
        reports: ["租金评估报告", "查看历史评估报告记录、一键导出 Word (.docx) 或复制旧报告快速新建。"],
        report_editor: ["撰写 / 编辑评估报告", "录入查勘信息、动态标的测算表与附件照片，一键生成原版排版 Word 报告。"],
        report_presets: ["机构与估价师证照库", "维护房地产估价机构信息、机构双证及注册房地产估价师资格证书预置库。"],
        staff: ["内部人员管理", "管理人员专属页面：添加、编辑、启停或重置第二类“内部人员”账号。"],
        wechat_oa: ["公众号同步配置", "配置微信服务号开发者参数与底部关注名片，实现电脑后台与小程序一键同步推文。"],
        settings: ["账号安全", "修改当前登录账号的密码。"],
    };
    const meta = titles[view] || ["管理后台", ""];
    viewTitle.textContent = meta[0];
    viewHint.textContent = meta[1];

    if (view === "dashboard") {
        loadArticles().catch(() => {});
        loadReportList().catch(() => {});
        loadInquiries().catch(() => {});
        loadPayments().catch(() => {});
        loadSubmissions().catch(() => {});
        loadMembers().catch(() => {});
    } else if (view === "articles") {
        loadArticles();
    } else if (view === "editor") {
        loadMaterials().then(renderArticleMaterialsPicker).catch(() => {});
    } else if (view === "inquiries") {
        loadInquiries();
    } else if (view === "materials") {
        loadArticles().then(renderMaterialArticlesPicker).catch(() => {});
        loadMaterials();
    } else if (view === "payments") {
        Promise.all([loadArticles(), loadMembers()]).then(populatePaymentSelectors).catch(() => {});
        loadPaymentSettings();
        loadPayments();
        loadAccessList();
    } else if (view === "submissions") {
        loadArticles().then(populateSubmissionArticleFilter).catch(() => {});
        loadSubmissions();
    } else if (view === "members") {
        loadMembers();
        loadDownloadLogs();
    } else if (view === "reports") {
        loadReportList();
        if (!state.reportPresetsLoaded) {
            loadReportPresets().catch(() => {});
        }
    } else if (view === "report_editor") {
        requestAnimationFrame(refreshAllReportItemTextareaHeights);
    } else if (view === "report_presets") {
        loadReportPresets();
    } else if (view === "staff") {
        loadStaff();
    } else if (view === "wechat_oa") {
        loadWechatOaSettings();
    }

    window.scrollTo({ top: 0, behavior: "smooth" });
}

document.querySelectorAll(".admin-nav [data-view]").forEach((button) => {
    button.addEventListener("click", () => {
        switchView(button.dataset.view);
    });
});

document.querySelectorAll("[data-dash-goto]").forEach((btn) => {
    btn.addEventListener("click", () => {
        switchView(btn.dataset.dashGoto);
    });
});

document.querySelector("#dashNewArticleBtn")?.addEventListener("click", () => fillForm(null));
document.querySelector("#dashNewReportBtn")?.addEventListener("click", () => openNewReportEditor());
document.querySelector("#dashUploadMaterialBtn")?.addEventListener("click", async () => {
    switchView("materials");
    await loadArticles().catch(() => {});
    resetMaterialForm();
    openModal("materialModal");
});
document.querySelector("#dashOpenPresetsBtn")?.addEventListener("click", () => switchView("report_presets"));

// ==================== 登录与会话 ====================
async function checkLogin() {
    const data = await request("/api/admin/me");
    if (data.user) {
        if (!data.user.is_admin) {
            window.location.href = "/materials";
            return;
        }
        state.currentUser = data.user;
        loginView.classList.add("hidden");
        adminView.classList.remove("hidden");
        const catLabel = userCategoryLabels[data.user.user_category] || userRoleLabels[data.user.role] || data.user.role;
        const displayTitle = data.user.is_manager
            ? data.user.username
            : (data.user.display_name || data.user.username);
        userInfo.textContent = `${displayTitle} · ${catLabel}`;
        document.querySelector("#navStaffBtn")?.classList.toggle("hidden", !data.user.is_manager);
        document.querySelector("#navWechatOaBtn")?.classList.toggle("hidden", !data.user.is_manager);
        const acctBanner = document.querySelector("#currentAccountBanner");
        if (acctBanner) {
            acctBanner.textContent = `当前登录账号：${data.user.username}${data.user.display_name && data.user.display_name !== data.user.username ? `（${data.user.display_name}）` : ""} · 人员类别：${catLabel}`;
        }
        initSidebarGroups();
        switchView("dashboard");
    } else {
        window.location.href = `/login?next=${encodeURIComponent("/admin")}`;
    }
}

document.querySelector("#loginForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = document.querySelector("#loginMessage");
    const form = event.currentTarget;
    try {
        await request("/api/admin/login", {
            method: "POST",
            body: JSON.stringify({
                username: form.elements.username.value,
                password: form.elements.password.value,
            }),
        });
        showMessage(message, "");
        await checkLogin();
    } catch (error) {
        showMessage(message, error.message, true);
    }
});

document.querySelector("#logoutBtn").addEventListener("click", async () => {
    await request("/api/admin/logout", { method: "POST", body: "{}" }).catch(() => {});
    window.location.href = "/";
});

// ==================== 富文本与图片工具 ====================
function updateCoverPreview(path) {
    const preview = document.querySelector("#coverPreview");
    const image = preview.querySelector("img");
    const code = preview.querySelector("code");

    if (!path) {
        preview.classList.remove("show");
        image.removeAttribute("src");
        code.textContent = "";
        return;
    }

    image.src = path;
    code.textContent = path;
    preview.classList.add("show");
}

function looksLikeHtml(value) {
    return /<\/?[a-z][\s\S]*>/i.test(value || "");
}

function textToHtml(value) {
    return String(value || "")
        .split(/\n+/)
        .filter(Boolean)
        .map((paragraph) => `<p>${escapeHtml(paragraph)}</p>`)
        .join("");
}

function editor() {
    return document.querySelector("#bodyEditor");
}

function syncEditorToTextarea() {
    const form = document.querySelector("#articleForm");
    form.elements.body.value = editor().innerHTML.trim();
}

function setEditorContent(value) {
    editor().innerHTML = looksLikeHtml(value) ? value : textToHtml(value);
    syncEditorToTextarea();
    updateToolbarState();
}

function applyInlineStyle(styles) {
    editor().focus();
    document.execCommand("fontSize", false, "4");
    editor().querySelectorAll("font[size='4']").forEach((node) => {
        const span = document.createElement("span");
        Object.assign(span.style, styles);
        span.innerHTML = node.innerHTML;
        node.replaceWith(span);
    });
    syncEditorToTextarea();
    updateToolbarState();
}

function currentBlock() {
    const selection = window.getSelection();
    if (!selection || !selection.rangeCount) {
        return null;
    }

    let node = selection.anchorNode;
    if (node && node.nodeType === Node.TEXT_NODE) {
        node = node.parentElement;
    }

    while (node && node !== editor()) {
        if (/^(P|DIV|LI|H2|H3|H4|BLOCKQUOTE)$/i.test(node.tagName)) {
            return node;
        }
        node = node.parentElement;
    }

    return null;
}

function applyBlockStyle(styles) {
    editor().focus();
    const block = currentBlock();
    if (block) {
        Object.assign(block.style, styles);
    }
    syncEditorToTextarea();
    updateToolbarState();
}

function updateToolbarState() {
    document.querySelectorAll("[data-command]").forEach((button) => {
        const command = button.dataset.command;
        if (!["bold", "italic", "underline", "justifyLeft", "justifyCenter", "justifyRight"].includes(command)) {
            return;
        }
        button.classList.toggle("active", document.queryCommandState(command));
    });
}

function fileFromBlob(blob, name = "pasted-image.jpg") {
    return new File([blob], name, { type: blob.type || "image/jpeg" });
}

function imageBlobFromDataUrl(dataUrl) {
    return fetch(dataUrl).then((response) => response.blob());
}

function loadImage(file) {
    return new Promise((resolve, reject) => {
        const image = new Image();
        const url = URL.createObjectURL(file);
        image.onload = () => {
            URL.revokeObjectURL(url);
            resolve(image);
        };
        image.onerror = () => {
            URL.revokeObjectURL(url);
            reject(new Error("图片读取失败，请换一张图片重试"));
        };
        image.src = url;
    });
}

async function normalizeImageFile(file, maxWidth = BODY_IMAGE_MAX_WIDTH) {
    if (!file || !file.type.startsWith("image/")) {
        return file;
    }
    if (file.type === "image/gif") {
        return file;
    }

    const image = await loadImage(file);
    const scale = Math.min(1, maxWidth / image.naturalWidth);
    const width = Math.max(1, Math.round(image.naturalWidth * scale));
    const height = Math.max(1, Math.round(image.naturalHeight * scale));

    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    context.drawImage(image, 0, 0, width, height);

    const blob = await new Promise((resolve) => {
        canvas.toBlob(resolve, "image/jpeg", IMAGE_QUALITY);
    });

    if (!blob) {
        return file;
    }

    const normalized = fileFromBlob(blob, file.name.replace(/\.[^.]+$/, ".jpg"));
    if (normalized.size <= IMAGE_UPLOAD_MAX_BYTES || normalized.size < file.size) {
        return normalized;
    }
    return file;
}

function insertBodyImage(path) {
    editor().focus();
    document.execCommand("insertHTML", false, `<p><img src="${escapeHtml(path)}" alt=""></p>`);
    syncEditorToTextarea();
}

async function uploadImageFile(file, options = {}) {
    const normalized = await normalizeImageFile(file, options.maxWidth || BODY_IMAGE_MAX_WIDTH);
    if (normalized.size > IMAGE_UPLOAD_MAX_BYTES) {
        throw new Error("图片大小不能超过 5MB，请压缩后再上传");
    }
    const data = new FormData();
    data.append("file", normalized);
    const response = await fetch("/api/admin/upload", {
        method: "POST",
        body: data,
        credentials: "same-origin",
    });
    const payload = await response.json();

    if (!response.ok || payload.ok === false) {
        throw new Error(payload.message || "上传失败");
    }

    return payload.path;
}

async function uploadImageFromDataUrl(dataUrl, options = {}) {
    const blob = await imageBlobFromDataUrl(dataUrl);
    const file = fileFromBlob(blob);
    return uploadImageFile(file, options);
}

function clipboardImageFiles(dataTransfer) {
    const fromFiles = Array.from(dataTransfer?.files || []).filter((file) => file.type.startsWith("image/"));
    const fromItems = Array.from(dataTransfer?.items || [])
        .filter((item) => item.kind === "file" && item.type.startsWith("image/"))
        .map((item) => item.getAsFile())
        .filter(Boolean);
    return fromFiles.length ? fromFiles : fromItems;
}

async function uploadClipboardImages(dataTransfer, options = {}) {
    const files = clipboardImageFiles(dataTransfer);
    const paths = [];
    for (const file of files) {
        paths.push(await uploadImageFile(file, options));
    }
    return paths;
}

function normalizePastedHtml(html) {
    const template = document.createElement("template");
    template.innerHTML = html;
    template.content.querySelectorAll("img").forEach((image) => {
        image.removeAttribute("width");
        image.removeAttribute("height");
        image.removeAttribute("style");
        image.alt = image.alt || "";
    });
    return template.innerHTML;
}

async function replaceDataImages(root, options = {}) {
    const images = Array.from(root.querySelectorAll("img[src^='data:image']"));
    for (const image of images) {
        const path = await uploadImageFromDataUrl(image.src, options);
        image.src = path;
        image.removeAttribute("width");
        image.removeAttribute("height");
        image.removeAttribute("style");
    }
    syncEditorToTextarea();
}

async function normalizeEditorImages() {
    await replaceDataImages(editor(), { maxWidth: BODY_IMAGE_MAX_WIDTH });
}

// ==================== 内容管理 & 独立内容编辑页 ====================
async function loadArticles() {
    const category = document.querySelector("#categoryFilter")?.value || "";
    const tag = document.querySelector("#tagFilter")?.value || "";
    const status = document.querySelector("#statusFilter")?.value || "";
    const params = new URLSearchParams();
    if (category) params.set("category", category);
    if (status) params.set("status", status);
    const data = await request(`/api/admin/articles?${params.toString()}`);
    state.articles = tag ? data.articles.filter((article) => article.tag === tag) : data.articles;
    renderRows();
    renderDashboard();
}

function updateTagFilterVisibility() {
    const categoryFilter = document.querySelector("#categoryFilter");
    const tagFilter = document.querySelector("#tagFilter");
    if (!categoryFilter || !tagFilter) return;
    const shouldShow = categoryFilter.value === "investment";
    tagFilter.classList.toggle("hidden", !shouldShow);
    tagFilter.disabled = !shouldShow;
    if (!shouldShow) {
        tagFilter.value = "";
    }
}

function renderRows() {
    const rows = document.querySelector("#articleRows");
    if (!rows) return;
    const kw = (document.querySelector("#articleKeywordSearch")?.value || "").trim().toLowerCase();
    const list = kw
        ? state.articles.filter((a) => `${a.title} ${a.tag || ""}`.toLowerCase().includes(kw))
        : state.articles;
    if (!list.length) {
        rows.innerHTML = '<tr><td colspan="6">暂无匹配的内容记录。</td></tr>';
        return;
    }
    rows.innerHTML = list.map((article) => `
        <tr>
            <td>
                <strong>${escapeHtml(article.title)}</strong>
                ${article.wx_draft_media_id ? `<br><span class="status-pill active" style="margin-top:4px;">${article.wx_publish_id ? "已发布服务号" : "已推服务号草稿"}</span>` : ""}
            </td>
            <td>${categoryLabels[article.category] || article.category}</td>
            <td>${escapeHtml(article.tag || "-")}</td>
            <td><span class="status-pill ${article.status === "published" ? "active" : (article.status === "archived" ? "disabled" : "pending")}">${statusLabels[article.status] || article.status}</span></td>
            <td>${formatDate(article.published_at)}</td>
            <td>
                <div class="inline-actions">
                    <button class="admin-btn light sm" type="button" data-edit="${article.id}">编辑</button>
                    <button class="admin-btn success sm" type="button" data-sync-wx="${article.id}">推公众号</button>
                    <button class="admin-btn danger sm" type="button" data-delete="${article.id}">删除</button>
                </div>
            </td>
        </tr>
    `).join("");
}

function renderDashboard() {
    const list = document.querySelector("#dashboardList");
    if (!list) return;
    const latest = state.articles.slice(0, 5);
    if (!latest.length) {
        list.innerHTML = '<p class="field-note">暂无已发布内容。</p>';
        return;
    }
    list.innerHTML = `
        <table class="article-table">
            <thead><tr><th>标题</th><th>栏目</th><th>状态</th><th>日期</th></tr></thead>
            <tbody>
                ${latest.map((article) => `
                    <tr>
                        <td><a href="javascript:void(0)" data-dash-edit-article="${article.id}" style="color:var(--navy);font-weight:700;">${escapeHtml(article.title)}</a></td>
                        <td>${categoryLabels[article.category] || article.category}</td>
                        <td><span class="status-pill ${article.status === "published" ? "active" : "pending"}">${statusLabels[article.status] || article.status}</span></td>
                        <td>${formatDate(article.published_at)}</td>
                    </tr>
                `).join("")}
            </tbody>
        </table>
    `;
}

document.querySelector("#dashboardList")?.addEventListener("click", (event) => {
    const editId = event.target.dataset.dashEditArticle;
    if (editId) {
        const art = state.articles.find((a) => String(a.id) === String(editId));
        if (art) fillForm(art);
    }
});

function updateTagHelp() {
    const form = document.querySelector("#articleForm");
    const tagInput = form.elements.tag;
    const help = document.querySelector("#tagHelp");
    const isInvestment = form.elements.category.value === "investment";

    if (isInvestment) {
        tagInput.placeholder = "房地产 / 车辆 / 物资设备 / 产权 / 租赁权 / 其他";
        help.textContent = "招商信息会按这里填写的细分类型在前台左侧菜单中筛选。";
        return;
    }

    tagInput.placeholder = "公告 / 交通工程 / 专业观察 / 房产推介";
    help.textContent = "非招商栏目可填写普通标签，用于列表和详情页展示。";
}

function normalizeInvestmentTag(payload) {
    if (payload.category === "investment" && !investmentTags.includes(payload.tag)) {
        payload.tag = payload.tag || "其他";
    }
    return payload;
}

function fillForm(article = null) {
    const form = document.querySelector("#articleForm");
    form.reset();
    form.elements.id.value = article?.id || "";
    form.elements.title.value = article?.title || "";
    form.elements.category.value = article?.category || "auction";
    form.elements.status.value = article?.status || "draft";
    form.elements.published_at.value = article?.published_at || new Date().toISOString().slice(0, 10);
    form.elements.sort_order.value = article?.sort_order || 0;
    form.elements.tag.value = article?.tag || "";
    form.elements.external_url.value = article?.external_url || "";
    form.elements.download_access.value = article?.download_access || "paid";
    form.elements.fee_amount.value = article?.fee_amount || "";
    form.elements.fee_note.value = article?.fee_note || "";
    form.elements.summary.value = article?.summary || "";
    setEditorContent(article?.body || "");
    form.elements.cover_image.value = article?.cover_image || "";
    state.selectedArticleMaterialIds = new Set((article?.material_ids || []).map((id) => Number(id)));

    const modeTitle = document.querySelector("#articleEditorModeTitle");
    if (modeTitle) {
        modeTitle.textContent = article?.id ? `正在编辑：${article.title}` : "发布新内容";
    }
    updateWxSyncBadge(article);

    updateTagHelp();
    updateCoverPreview(form.elements.cover_image.value);
    showMessage(document.querySelector("#editorMessage"), "");
    switchView("editor");
    renderArticleMaterialsPicker();
}

function formPayload() {
    const form = document.querySelector("#articleForm");
    syncEditorToTextarea();
    return normalizeInvestmentTag({
        title: form.elements.title.value,
        category: form.elements.category.value,
        status: form.elements.status.value,
        published_at: form.elements.published_at.value,
        sort_order: form.elements.sort_order.value,
        tag: form.elements.tag.value,
        external_url: form.elements.external_url.value,
        download_access: form.elements.download_access.value,
        fee_amount: form.elements.fee_amount.value,
        fee_note: form.elements.fee_note.value,
        summary: form.elements.summary.value,
        body: form.elements.body.value,
        cover_image: form.elements.cover_image.value,
        material_ids: Array.from(state.selectedArticleMaterialIds),
    });
}

function previewCurrent() {
    const payload = formPayload();
    if (payload.external_url) {
        window.open(payload.external_url, "_blank", "noopener");
        return;
    }
    const id = document.querySelector("#articleForm").elements.id.value;
    if (id) {
        window.open(`article.html?id=${id}`, "_blank", "noopener");
    } else {
        alert("请先保存内容后再预览详情页。");
    }
}

document.querySelector("#categoryFilter").addEventListener("change", () => {
    updateTagFilterVisibility();
    loadArticles();
});
document.querySelector("#tagFilter").addEventListener("change", loadArticles);
document.querySelector("#statusFilter").addEventListener("change", loadArticles);
document.querySelector("#articleKeywordSearch")?.addEventListener("input", renderRows);
document.querySelector("#newArticleBtn").addEventListener("click", () => fillForm(null));
document.querySelector("#backToArticlesBtn")?.addEventListener("click", () => switchView("articles"));
document.querySelector("#clearFormBtn").addEventListener("click", () => fillForm(null));
document.querySelector("#previewBtn").addEventListener("click", previewCurrent);
document.querySelector("#articleForm").elements.category.addEventListener("change", updateTagHelp);

editor().addEventListener("input", () => {
    syncEditorToTextarea();
    updateToolbarState();
});
editor().addEventListener("keyup", updateToolbarState);
editor().addEventListener("mouseup", updateToolbarState);
document.addEventListener("selectionchange", () => {
    if (document.activeElement === editor()) {
        updateToolbarState();
    }
});

document.querySelectorAll("[data-command]").forEach((button) => {
    button.addEventListener("click", () => {
        editor().focus();
        document.execCommand(button.dataset.command, false, null);
        syncEditorToTextarea();
        updateToolbarState();
    });
});

document.querySelector("#fontSizeSelect").addEventListener("change", (event) => {
    const size = event.target.value;
    if (!size) return;
    applyInlineStyle({ fontSize: size });
    event.target.value = "";
});

document.querySelector("#lineHeightSelect").addEventListener("change", (event) => {
    const lineHeight = event.target.value;
    if (!lineHeight) return;
    applyBlockStyle({ lineHeight });
    event.target.value = "";
});

document.querySelector("#blockFormatSelect").addEventListener("change", (event) => {
    const format = event.target.value;
    if (!format) return;
    editor().focus();
    document.execCommand("formatBlock", false, format);
    event.target.value = "";
    syncEditorToTextarea();
    updateToolbarState();
});

document.querySelector("#textColorInput").addEventListener("input", (event) => {
    applyInlineStyle({ color: event.target.value });
});

document.querySelector("#bodyImageBtn").addEventListener("click", () => {
    document.querySelector("#bodyImageUpload").click();
});

function updateWxSyncBadge(article) {
    const badge = document.querySelector("#wxSyncStatusBadge");
    if (!badge) return;
    if (article && article.wx_draft_media_id) {
        const label = article.wx_publish_id ? "已同步并发布至服务号" : "已同步至服务号草稿箱";
        const ts = article.wx_synced_at ? ` · ${formatDateTime(article.wx_synced_at)}` : "";
        badge.textContent = `${label}${ts}`;
        badge.className = "status-pill active";
    } else {
        badge.textContent = "";
        badge.className = "status-pill hidden";
    }
}

async function saveCurrentArticle() {
    const form = document.querySelector("#articleForm");
    const id = form.elements.id.value;
    const message = document.querySelector("#editorMessage");
    showMessage(message, "正在整理正文图片并保存，请稍候...");
    await normalizeEditorImages();
    const saved = await request(id ? `/api/admin/articles/${id}` : "/api/admin/articles", {
        method: id ? "PUT" : "POST",
        body: JSON.stringify(formPayload()),
    });
    form.elements.id.value = saved.article.id;
    const modeTitle = document.querySelector("#articleEditorModeTitle");
    if (modeTitle) modeTitle.textContent = `正在编辑：${saved.article.title}`;
    updateWxSyncBadge(saved.article);
    await loadArticles();
    return saved.article;
}

document.querySelectorAll("[data-apply-template]").forEach((btn) => {
    btn.addEventListener("click", async () => {
        const templateId = btn.dataset.applyTemplate;
        const form = document.querySelector("#articleForm");
        const message = document.querySelector("#editorMessage");
        const existingText = (editor().innerText || "").trim();
        let bodyText = "";
        if (existingText) {
            if (!confirm("当前正文已有内容。点击「确定」将把现有文字自动套入所选模板并重新排版；点击「取消」放弃。")) {
                return;
            }
            bodyText = existingText;
        }
        showMessage(message, "正在生成公众号精美排版模板...");
        try {
            const res = await request("/api/admin/article-templates/render", {
                method: "POST",
                body: JSON.stringify({
                    template_id: templateId,
                    title: form.elements.title.value.trim() || "拍卖公告",
                    summary: form.elements.summary.value.trim(),
                    body_text: bodyText,
                    published_at: form.elements.published_at.value,
                    include_footer: true,
                }),
            });
            setEditorContent(res.html);
            showMessage(message, "已套用精美排版模板！可直接点击正文中的文字或插入图片进行修改。");
        } catch (error) {
            showMessage(message, error.message, true);
        }
    });
});

document.querySelector("#insertBrandFooterBtn")?.addEventListener("click", async () => {
    const message = document.querySelector("#editorMessage");
    try {
        const data = await request("/api/admin/article-templates");
        if (data.footer_html) {
            editor().innerHTML = `${editor().innerHTML}${data.footer_html}`;
            syncEditorToTextarea();
            showMessage(message, "已将「山东众信底部关注名片」插入正文末尾。");
        }
    } catch (error) {
        showMessage(message, error.message, true);
    }
});

document.querySelector("#articleRows").addEventListener("click", async (event) => {
    const editId = event.target.dataset.edit;
    const syncWxId = event.target.dataset.syncWx;
    const deleteId = event.target.dataset.delete;
    const listMsg = document.querySelector("#articlesListMessage");
    if (editId) {
        const article = state.articles.find((item) => String(item.id) === editId);
        fillForm(article);
        return;
    }
    if (syncWxId) {
        const btn = event.target;
        btn.disabled = true;
        showMessage(listMsg, "正在上传图片并推送到服务号草稿箱，请稍候...");
        try {
            const res = await request(`/api/admin/articles/${syncWxId}/sync-wechat`, {
                method: "POST",
                body: JSON.stringify({ publish_now: false }),
            });
            showMessage(listMsg, res.message || "已推送到服务号草稿箱。");
            await loadArticles();
        } catch (error) {
            showMessage(listMsg, error.message, true);
        } finally {
            btn.disabled = false;
        }
        return;
    }
    if (deleteId && confirm("确定删除这条内容吗？")) {
        await request(`/api/admin/articles/${deleteId}`, { method: "DELETE" });
        await loadArticles();
    }
});

document.querySelector("#articleForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = document.querySelector("#editorMessage");
    try {
        await saveCurrentArticle();
        showMessage(message, "内容已保存并同步到官网与小程序。点击左上角“返回内容列表”可回到总览。");
    } catch (error) {
        showMessage(message, error.message, true);
    }
});

async function handleSaveAndSyncWechat(publishNow) {
    const form = document.querySelector("#articleForm");
    if (!form.reportValidity()) return;
    if (publishNow && !confirm("确认将本文章同步并直接提交到服务号发布队列吗？（不占用每月4次群发次数，生成永久可分享推文）")) {
        return;
    }
    const message = document.querySelector("#editorMessage");
    const draftBtn = document.querySelector("#saveAndSyncWxBtn");
    const pubBtn = document.querySelector("#syncAndPublishWxBtn");
    if (draftBtn) draftBtn.disabled = true;
    if (pubBtn) pubBtn.disabled = true;
    try {
        const article = await saveCurrentArticle();
        showMessage(message, "官网与小程序已保存，正在转存图片并同步至服务号，请稍候...");
        const syncRes = await request(`/api/admin/articles/${article.id}/sync-wechat`, {
            method: "POST",
            body: JSON.stringify({ publish_now: publishNow }),
        });
        updateWxSyncBadge(syncRes.article);
        showMessage(message, `全网同步成功：官网与小程序已更新；${syncRes.message || "已推送至服务号。"}`);
        await loadArticles();
    } catch (error) {
        showMessage(message, `官网与小程序已保存，但同步服务号失败：${error.message}`, true);
    } finally {
        if (draftBtn) draftBtn.disabled = false;
        if (pubBtn) pubBtn.disabled = false;
    }
}

document.querySelector("#saveAndSyncWxBtn")?.addEventListener("click", () => handleSaveAndSyncWechat(false));
document.querySelector("#syncAndPublishWxBtn")?.addEventListener("click", () => handleSaveAndSyncWechat(true));

// ==================== 公众号（服务号）同步配置 ====================
async function loadWechatOaSettings() {
    if (!state.currentUser?.is_manager) return;
    const msg = document.querySelector("#wechatOaMessage");
    try {
        const data = await request("/api/admin/wechat-oa/settings");
        const s = data.settings || {};
        const form = document.querySelector("#wechatOaForm");
        if (!form) return;
        form.elements.wx_oa_appid.value = s.wx_oa_appid || "wx49151001a12b381a";
        form.elements.wx_oa_appsecret.value = "";
        form.elements.wx_oa_author.value = s.wx_oa_author || "山东众信";
        form.elements.wx_oa_default_cover.value = s.wx_oa_default_cover || "assets/share-cover.jpg";
        form.elements.wx_oa_miniprogram_qr.value = s.wx_oa_miniprogram_qr || "";
        const autoFooter = document.querySelector("#wxAutoFooterCheck");
        if (autoFooter) autoFooter.checked = s.wx_oa_auto_footer !== false;
        const secretHint = document.querySelector("#wxSecretStatusHint");
        if (secretHint) {
            secretHint.textContent = s.has_secret
                ? `状态：${s.secret_hint || "已配置"}（留空保存将保留原密钥）`
                : "状态：尚未配置 AppSecret，请填写服务号开发者密码后保存";
        }
        const ipCode = document.querySelector("#wxServerIpCode");
        if (ipCode && s.server_ip) ipCode.textContent = s.server_ip;
        showMessage(msg, "");
    } catch (error) {
        showMessage(msg, error.message, true);
    }
}

document.querySelector("#copyServerIpBtn")?.addEventListener("click", async () => {
    const ip = document.querySelector("#wxServerIpCode")?.textContent?.trim() || "124.222.51.198";
    try {
        await navigator.clipboard.writeText(ip);
        showMessage(document.querySelector("#wechatOaMessage"), `已复制服务器公网 IP：${ip}`);
    } catch (_) {
        prompt("请复制服务器 IP 添加到公众号白名单：", ip);
    }
});

document.querySelector("#wxMpQrUpload")?.addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const msg = document.querySelector("#wechatOaMessage");
    showMessage(msg, "正在上传小程序码图片...");
    try {
        const path = await uploadImageFile(file, { maxWidth: 800 });
        document.querySelector("#wechatOaForm").elements.wx_oa_miniprogram_qr.value = path;
        showMessage(msg, `小程序码已上传：${path}，请点击“保存公众号配置”生效。`);
    } catch (error) {
        showMessage(msg, error.message, true);
    } finally {
        event.target.value = "";
    }
});

document.querySelector("#wechatOaForm")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const msg = document.querySelector("#wechatOaMessage");
    try {
        await request("/api/admin/wechat-oa/settings", {
            method: "PUT",
            body: JSON.stringify({
                wx_oa_appid: form.elements.wx_oa_appid.value.trim(),
                wx_oa_appsecret: form.elements.wx_oa_appsecret.value.trim(),
                wx_oa_author: form.elements.wx_oa_author.value.trim(),
                wx_oa_default_cover: form.elements.wx_oa_default_cover.value.trim(),
                wx_oa_miniprogram_qr: form.elements.wx_oa_miniprogram_qr.value.trim(),
                wx_oa_auto_footer: document.querySelector("#wxAutoFooterCheck").checked,
            }),
        });
        await loadWechatOaSettings();
        showMessage(msg, "公众号同步配置已保存。可点击「测试服务号连接」确认是否连通。");
    } catch (error) {
        showMessage(msg, error.message, true);
    }
});

document.querySelector("#testWechatOaBtn")?.addEventListener("click", async () => {
    const msg = document.querySelector("#wechatOaMessage");
    const btn = document.querySelector("#testWechatOaBtn");
    if (btn) btn.disabled = true;
    showMessage(msg, "正在连接微信服务器验证服务号凭证，请稍候...");
    try {
        const res = await request("/api/admin/wechat-oa/test", { method: "POST", body: "{}" });
        showMessage(msg, res.message || "连接成功！");
    } catch (error) {
        showMessage(msg, error.message, true);
    } finally {
        if (btn) btn.disabled = false;
    }
});

document.querySelector("#coverUpload").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const message = document.querySelector("#editorMessage");
    const uploadInput = event.currentTarget;
    uploadInput.disabled = true;
    showMessage(message, "封面图上传中，请稍候...");
    try {
        const path = await uploadImageFile(file, { maxWidth: COVER_IMAGE_MAX_WIDTH });
        document.querySelector("#articleForm").elements.cover_image.value = path;
        updateCoverPreview(path);
        showMessage(message, `封面图已上传：${path}`);
    } catch (error) {
        showMessage(message, error.message, true);
    } finally {
        uploadInput.disabled = false;
        uploadInput.value = "";
    }
});

document.querySelector("#bodyImageUpload").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const message = document.querySelector("#editorMessage");
    const input = event.currentTarget;
    input.disabled = true;
    showMessage(message, "正文图片上传中，请稍候...");
    try {
        const path = await uploadImageFile(file);
        insertBodyImage(path);
        showMessage(message, "正文图片已插入。");
    } catch (error) {
        showMessage(message, error.message, true);
    } finally {
        input.disabled = false;
        input.value = "";
    }
});

document.querySelector("#articleForm").elements.cover_image.addEventListener("input", (event) => {
    updateCoverPreview(event.target.value);
});

editor().addEventListener("paste", async (event) => {
    const clipboard = event.clipboardData;
    if (!clipboard) return;
    const message = document.querySelector("#editorMessage");
    const imageFiles = clipboardImageFiles(clipboard);
    const html = clipboard.getData("text/html");

    if (imageFiles.length) {
        event.preventDefault();
        showMessage(message, "正在上传粘贴的图片，请稍候...");
        try {
            const paths = await uploadClipboardImages(clipboard, { maxWidth: BODY_IMAGE_MAX_WIDTH });
            paths.forEach(insertBodyImage);
            showMessage(message, "粘贴图片已上传并插入正文。");
        } catch (error) {
            showMessage(message, error.message, true);
        }
        return;
    }

    if (html && html.includes("data:image")) {
        event.preventDefault();
        showMessage(message, "正在处理粘贴内容里的图片，请稍候...");
        try {
            const template = document.createElement("template");
            template.innerHTML = normalizePastedHtml(html);
            await replaceDataImages(template.content, { maxWidth: BODY_IMAGE_MAX_WIDTH });
            document.execCommand("insertHTML", false, template.innerHTML);
            syncEditorToTextarea();
            showMessage(message, "粘贴内容已整理完成。");
        } catch (error) {
            showMessage(message, error.message, true);
        }
        return;
    }

    if (html) {
        event.preventDefault();
        document.execCommand("insertHTML", false, normalizePastedHtml(html));
        syncEditorToTextarea();
    }
});

document.querySelector("#articleForm").elements.cover_image.addEventListener("paste", async (event) => {
    const coverInput = event.currentTarget;
    const clipboard = event.clipboardData;
    if (!clipboard) return;
    const imageFiles = clipboardImageFiles(clipboard);
    const html = clipboard.getData("text/html");
    const pastedImage = html ? new DOMParser().parseFromString(html, "text/html").querySelector("img") : null;
    if (!imageFiles.length && !pastedImage) return;

    event.preventDefault();
    const message = document.querySelector("#editorMessage");
    showMessage(message, "正在上传粘贴的封面图，请稍候...");
    try {
        let path = "";
        if (imageFiles.length) {
            path = await uploadImageFile(imageFiles[0], { maxWidth: COVER_IMAGE_MAX_WIDTH });
        } else if (pastedImage.src.startsWith("data:image")) {
            path = await uploadImageFromDataUrl(pastedImage.src, { maxWidth: COVER_IMAGE_MAX_WIDTH });
        } else {
            path = pastedImage.src;
        }
        coverInput.value = path;
        updateCoverPreview(path);
        showMessage(message, `封面图已上传：${path}`);
    } catch (error) {
        showMessage(message, error.message, true);
    }
});

// ==================== 客户需求总览 ====================
async function loadInquiries() {
    const status = document.querySelector("#inquiryStatusFilter")?.value || "";
    const params = new URLSearchParams();
    if (status) params.set("status", status);
    const data = await request(`/api/admin/inquiries?${params.toString()}`);
    state.inquiries = data.inquiries || [];
    if (!status) {
        state.todoCounts.inquiries = state.inquiries.filter((i) => i.status === "new").length;
        syncTodoBadgesAndDashboard();
    }
    renderInquiryRows();
}

function renderInquiryRows() {
    const rows = document.querySelector("#inquiryRows");
    if (!rows) return;
    if (!state.inquiries.length) {
        rows.innerHTML = '<tr><td colspan="6">暂无客户需求。</td></tr>';
        return;
    }
    rows.innerHTML = state.inquiries.map((inquiry) => `
        <tr>
            <td><strong>${escapeHtml(inquiry.name)}</strong><br><a href="tel:${escapeHtml(inquiry.phone)}">${escapeHtml(inquiry.phone)}</a></td>
            <td>${escapeHtml(inquiry.company)}<br><span class="status-pill">${escapeHtml(inquiry.topic)}</span></td>
            <td class="inquiry-message">${escapeHtml(inquiry.message)}</td>
            <td><span class="status-pill ${inquiry.status === "new" ? "pending" : (inquiry.status === "closed" ? "active" : "")}">${inquiryStatusLabels[inquiry.status] || inquiry.status}</span></td>
            <td>${escapeHtml(formatDateTime(inquiry.created_at))}</td>
            <td>
                <div class="inline-actions">
                    <select data-inquiry-status="${inquiry.id}" style="padding:5px 8px;border:1px solid var(--line);">
                        <option value="new" ${inquiry.status === "new" ? "selected" : ""}>待处理</option>
                        <option value="contacted" ${inquiry.status === "contacted" ? "selected" : ""}>已联系</option>
                        <option value="closed" ${inquiry.status === "closed" ? "selected" : ""}>已完成</option>
                    </select>
                    <button class="admin-btn danger sm" type="button" data-delete-inquiry="${inquiry.id}">删除</button>
                </div>
            </td>
        </tr>
    `).join("");
}

document.querySelector("#inquiryStatusFilter").addEventListener("change", loadInquiries);
document.querySelector("#refreshInquiriesBtn").addEventListener("click", loadInquiries);

document.querySelector("#inquiryRows").addEventListener("change", async (event) => {
    const inquiryId = event.target.dataset.inquiryStatus;
    if (!inquiryId) return;
    const message = document.querySelector("#inquiryMessage");
    try {
        await request(`/api/admin/inquiries/${inquiryId}`, {
            method: "PUT",
            body: JSON.stringify({ status: event.target.value }),
        });
        showMessage(message, "需求状态已更新。");
        await loadInquiries();
    } catch (error) {
        showMessage(message, error.message, true);
    }
});

document.querySelector("#inquiryRows").addEventListener("click", async (event) => {
    const inquiryId = event.target.dataset.deleteInquiry;
    if (!inquiryId || !confirm("确定删除这条客户需求吗？")) return;
    const message = document.querySelector("#inquiryMessage");
    try {
        await request(`/api/admin/inquiries/${inquiryId}`, { method: "DELETE" });
        showMessage(message, "客户需求已删除。");
        await loadInquiries();
    } catch (error) {
        showMessage(message, error.message, true);
    }
});

// ==================== 账号安全 ====================
document.querySelector("#passwordForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const message = document.querySelector("#passwordMessage");
    const oldPassword = form.elements.old_password.value;
    const newPassword = form.elements.new_password.value;
    const confirmPassword = form.elements.confirm_password.value;

    if (newPassword !== confirmPassword) {
        showMessage(message, "两次输入的新密码不一致。", true);
        return;
    }
    if (oldPassword === newPassword) {
        showMessage(message, "新密码不能与当前密码相同。", true);
        return;
    }
    if (newPassword.length < 8 || !/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
        showMessage(message, "新密码至少 8 位，并同时包含字母和数字。", true);
        return;
    }

    try {
        await request("/api/admin/password", {
            method: "POST",
            body: JSON.stringify({
                old_password: oldPassword,
                new_password: newPassword,
            }),
        });
        form.reset();
        showMessage(message, "密码已更新，其他设备上的后台登录已退出。");
    } catch (error) {
        showMessage(message, error.message, true);
    }
});

// ==================== 响应文件库（总览列表 + 弹窗上传/编辑） ====================
function formatFileSize(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

function renderMaterialArticlesPicker() {
    const box = document.querySelector("#materialArticlesPicker");
    if (!box) return;
    const q = (document.querySelector("#materialArticlesSearch")?.value || "").trim().toLowerCase();
    const candidates = state.articles.filter((a) => {
        if (a.category !== "auction" && a.category !== "investment") return false;
        if (q && !a.title.toLowerCase().includes(q)) return false;
        return true;
    });
    if (!candidates.length) {
        box.innerHTML = '<span class="field-note">暂无匹配的拍卖或招商公告。</span>';
        return;
    }
    box.innerHTML = candidates.map((a) => `
        <label class="picker-item">
            <input type="checkbox" data-mat-article-id="${a.id}" ${state.selectedMaterialArticleIds.has(Number(a.id)) ? "checked" : ""}>
            <span>[${categoryLabels[a.category] || a.category}] ${escapeHtml(a.title)}（${formatDate(a.published_at)}）</span>
        </label>
    `).join("");
}

function renderArticleMaterialsPicker() {
    const box = document.querySelector("#articleMaterialsPicker");
    if (!box) return;
    const q = (document.querySelector("#articleMaterialsSearch")?.value || "").trim().toLowerCase();
    const candidates = state.materials.filter((m) => {
        if (q && !`${m.title} ${m.original_name} ${m.project_name}`.toLowerCase().includes(q)) return false;
        return true;
    });
    if (!candidates.length) {
        box.innerHTML = '<span class="field-note">资料库暂无文件，请先在“响应文件库”上传。</span>';
        return;
    }
    box.innerHTML = candidates.map((m) => `
        <label class="picker-item">
            <input type="checkbox" data-art-material-id="${m.id}" ${state.selectedArticleMaterialIds.has(Number(m.id)) ? "checked" : ""}>
            <span>
                <strong>${escapeHtml(m.title)}</strong>（${escapeHtml(m.original_name)}）
                ${m.is_common ? '<em class="status-pill active" style="margin-left:6px;">通用模板·拍卖公告默认包含</em>' : ""}
                ${m.status !== "published" ? '<em class="status-pill disabled" style="margin-left:6px;">已下架</em>' : ""}
            </span>
        </label>
    `).join("");
}

function resetMaterialForm() {
    const form = document.querySelector("#materialForm");
    form.reset();
    form.elements.id.value = "";
    document.querySelector("#materialIsCommon").checked = false;
    state.selectedMaterialArticleIds = new Set();
    renderMaterialArticlesPicker();
    document.querySelector("#materialFormTitle").textContent = "上传响应文件 / 模板（支持批量多文件）";
    document.querySelector("#materialCurrentFile").textContent = "";
    showMessage(document.querySelector("#materialModalMessage"), "");
}

function fillMaterialForm(material) {
    const form = document.querySelector("#materialForm");
    form.elements.id.value = material.id;
    form.elements.title.value = material.title || "";
    form.elements.project_name.value = material.project_name || "";
    form.elements.category.value = material.category || "响应文件";
    form.elements.status.value = material.status || "published";
    form.elements.sort_order.value = material.sort_order || 0;
    form.elements.summary.value = material.summary || "";
    document.querySelector("#materialIsCommon").checked = Boolean(material.is_common);
    state.selectedMaterialArticleIds = new Set((material.article_ids || []).map((id) => Number(id)));
    renderMaterialArticlesPicker();
    document.querySelector("#materialFileInput").value = "";
    document.querySelector("#materialFormTitle").textContent = `编辑资料：${material.title}`;
    document.querySelector("#materialCurrentFile").textContent = `当前文件：${material.original_name}（${formatFileSize(material.file_size)}）`;
    showMessage(document.querySelector("#materialModalMessage"), "");
    openModal("materialModal");
}

async function loadMaterials() {
    const status = document.querySelector("#materialStatusFilter")?.value || "";
    const cat = document.querySelector("#materialCategoryFilter")?.value || "";
    const params = new URLSearchParams();
    if (status) params.set("status", status);
    if (cat) params.set("category", cat);
    const data = await request(`/api/admin/materials?${params.toString()}`);
    state.materials = data.materials || [];
    renderMaterialRows();
}

function renderMaterialRows() {
    const rows = document.querySelector("#materialRows");
    if (!rows) return;
    const kw = (document.querySelector("#materialKeywordSearch")?.value || "").trim().toLowerCase();
    const list = kw
        ? state.materials.filter((m) => `${m.title} ${m.original_name} ${m.project_name || ""}`.toLowerCase().includes(kw))
        : state.materials;
    if (!list.length) {
        rows.innerHTML = '<tr><td colspan="6">暂无响应文件，点击右上角“+ 上传响应文件 / 模板”添加。</td></tr>';
        return;
    }
    rows.innerHTML = list.map((item) => {
        const linked = item.linked_articles || [];
        const linksHtml = linked.map((a) =>
            `<a href="article.html?id=${a.id}" target="_blank" rel="noopener">${escapeHtml(a.title)}</a>`
        ).join("<br>");
        const scopeHtml = [
            item.is_common ? '<span class="status-pill active">全部拍卖公告通用</span>' : "",
            linksHtml,
        ].filter(Boolean).join("<br>") || "-";
        return `
            <tr>
                <td><strong>${escapeHtml(item.title)}</strong>${item.project_name ? `<br><span class="field-note">项目：${escapeHtml(item.project_name)}</span>` : ""}</td>
                <td>${escapeHtml(item.category)}</td>
                <td>${escapeHtml(item.original_name)}<br><span class="field-note">${formatFileSize(item.file_size)} · ${escapeHtml(formatDateTime(item.updated_at))}</span></td>
                <td>${scopeHtml}</td>
                <td><span class="status-pill ${item.status === "published" ? "active" : "disabled"}">${item.status === "published" ? "已上架" : "已下架"}</span><br><span class="field-note">下载 ${item.download_count || 0} 次</span></td>
                <td>
                    <div class="inline-actions">
                        <button class="admin-btn light sm" type="button" data-edit-material="${item.id}">编辑</button>
                        <button class="admin-btn light sm" type="button" data-toggle-material="${item.id}" data-next-status="${item.status === "published" ? "archived" : "published"}">${item.status === "published" ? "下架" : "上架"}</button>
                        <a class="admin-btn light sm" href="/api/materials/${item.id}/download">下载</a>
                        <button class="admin-btn danger sm" type="button" data-delete-material="${item.id}">删除</button>
                    </div>
                </td>
            </tr>
        `;
    }).join("");
}

document.querySelector("#openUploadMaterialModalBtn")?.addEventListener("click", async () => {
    if (!state.articles.length) {
        await loadArticles().catch(() => {});
    }
    resetMaterialForm();
    openModal("materialModal");
});

document.querySelector("#materialArticlesPicker").addEventListener("change", (event) => {
    const aid = Number(event.target.dataset.matArticleId);
    if (!aid) return;
    if (event.target.checked) {
        state.selectedMaterialArticleIds.add(aid);
    } else {
        state.selectedMaterialArticleIds.delete(aid);
    }
});

document.querySelector("#materialArticlesSearch").addEventListener("input", renderMaterialArticlesPicker);
document.querySelector("#selectAllArticlesBtn").addEventListener("click", () => {
    state.articles.filter((a) => a.category === "auction").forEach((a) => state.selectedMaterialArticleIds.add(Number(a.id)));
    renderMaterialArticlesPicker();
});
document.querySelector("#clearAllArticlesBtn").addEventListener("click", () => {
    state.selectedMaterialArticleIds = new Set();
    renderMaterialArticlesPicker();
});

document.querySelector("#articleMaterialsPicker").addEventListener("change", (event) => {
    const mid = Number(event.target.dataset.artMaterialId);
    if (!mid) return;
    if (event.target.checked) {
        state.selectedArticleMaterialIds.add(mid);
    } else {
        state.selectedArticleMaterialIds.delete(mid);
    }
});
document.querySelector("#articleMaterialsSearch").addEventListener("input", renderArticleMaterialsPicker);

document.querySelector("#materialForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const modalMsg = document.querySelector("#materialModalMessage");
    const listMsg = document.querySelector("#materialMessage");
    const submitBtn = form.querySelector('button[type="submit"]');
    const id = form.elements.id.value;
    const fileInput = document.querySelector("#materialFileInput");
    const files = Array.from(fileInput.files || []);
    const titleVal = form.elements.title.value.trim();

    if (!id && !files.length) {
        showMessage(modalMsg, "请选择至少一个要上传的响应文件。", true);
        return;
    }
    if (id && !titleVal) {
        showMessage(modalMsg, "编辑资料时请填写资料名称。", true);
        return;
    }
    const totalSize = files.reduce((sum, f) => sum + f.size, 0);
    if (totalSize > 20 * 1024 * 1024) {
        showMessage(modalMsg, "单次上传文件总大小不能超过 20MB，请分批上传。", true);
        return;
    }

    const formData = new FormData();
    formData.append("title", titleVal);
    formData.append("project_name", form.elements.project_name.value.trim());
    formData.append("category", form.elements.category.value);
    formData.append("status", form.elements.status.value);
    formData.append("is_common", document.querySelector("#materialIsCommon").checked ? "1" : "0");
    formData.append("article_ids", Array.from(state.selectedMaterialArticleIds).join(","));
    formData.append("sort_order", form.elements.sort_order.value || "0");
    formData.append("summary", form.elements.summary.value.trim());
    files.forEach((f) => formData.append("files", f, f.name));

    submitBtn.disabled = true;
    showMessage(modalMsg, files.length > 1 ? `正在批量上传 ${files.length} 个文件，请稍候...` : "正在上传保存，请稍候...");
    try {
        const response = await fetch(id ? `/api/admin/materials/${id}` : "/api/admin/materials", {
            method: "POST",
            credentials: "same-origin",
            body: formData,
        });
        const data = await response.json();
        if (!response.ok || data.ok === false) {
            throw new Error(data.message || "保存失败");
        }
        resetMaterialForm();
        closeModal("materialModal");
        const countText = data.count && data.count > 1 ? `已批量上传 ${data.count} 份资料` : "资料已保存";
        showMessage(listMsg, `${countText}，已上架文件会立即生效。`);
        await loadMaterials();
    } catch (error) {
        showMessage(modalMsg, error.message, true);
    } finally {
        submitBtn.disabled = false;
    }
});

document.querySelector("#materialStatusFilter").addEventListener("change", loadMaterials);
document.querySelector("#materialCategoryFilter")?.addEventListener("change", loadMaterials);
document.querySelector("#materialKeywordSearch")?.addEventListener("input", renderMaterialRows);
document.querySelector("#refreshMaterialsBtn").addEventListener("click", loadMaterials);

document.querySelector("#materialRows").addEventListener("click", async (event) => {
    const message = document.querySelector("#materialMessage");
    const editId = event.target.dataset.editMaterial;
    const toggleId = event.target.dataset.toggleMaterial;
    const deleteId = event.target.dataset.deleteMaterial;

    if (editId) {
        if (!state.articles.length) {
            await loadArticles().catch(() => {});
        }
        const material = state.materials.find((m) => String(m.id) === editId);
        if (material) fillMaterialForm(material);
        return;
    }
    if (toggleId) {
        const nextStatus = event.target.dataset.nextStatus;
        try {
            await request(`/api/admin/materials/${toggleId}`, {
                method: "PUT",
                body: JSON.stringify({ status: nextStatus }),
            });
            showMessage(message, nextStatus === "published" ? "资料已上架。" : "资料已下架。");
            await loadMaterials();
        } catch (error) {
            showMessage(message, error.message, true);
        }
        return;
    }
    if (deleteId && confirm("确定删除这份资料及服务器文件吗？")) {
        try {
            await request(`/api/admin/materials/${deleteId}`, { method: "DELETE" });
            showMessage(message, "资料已删除。");
            await loadMaterials();
        } catch (error) {
            showMessage(message, error.message, true);
        }
    }
});

// ==================== 报名材料审阅 ====================
function populateSubmissionArticleFilter() {
    const select = document.querySelector("#submissionArticleFilter");
    if (!select) return;
    const prev = select.value;
    const candidates = state.articles.filter((a) => a.category === "auction" || a.category === "investment");
    select.innerHTML = '<option value="">全部公告 / 项目</option>' + candidates.map((a) =>
        `<option value="${a.id}">[${categoryLabels[a.category] || a.category}] ${escapeHtml(a.title)} (${formatDate(a.published_at)})</option>`
    ).join("");
    if (prev) select.value = prev;
}

function updateSubmissionExportHref() {
    const btn = document.querySelector("#exportSubmissionsBtn");
    if (!btn) return;
    const params = new URLSearchParams();
    const aid = document.querySelector("#submissionArticleFilter")?.value || "";
    const st = document.querySelector("#submissionStatusFilter")?.value || "";
    const q = (document.querySelector("#submissionSearch")?.value || "").trim();
    if (aid) params.set("article_id", aid);
    if (st) params.set("status", st);
    if (q) params.set("q", q);
    const qs = params.toString();
    btn.href = qs ? `/api/admin/submissions/export.zip?${qs}` : "/api/admin/submissions/export.zip";
}

async function loadSubmissions() {
    const params = new URLSearchParams();
    const aid = document.querySelector("#submissionArticleFilter")?.value || "";
    const st = document.querySelector("#submissionStatusFilter")?.value || "";
    const q = (document.querySelector("#submissionSearch")?.value || "").trim();
    if (aid) params.set("article_id", aid);
    if (st) params.set("status", st);
    if (q) params.set("q", q);
    updateSubmissionExportHref();
    const data = await request(`/api/admin/submissions?${params.toString()}`);
    state.submissions = data.submissions || [];
    const counts = data.counts || {};
    state.todoCounts.submissions = counts.submitted || 0;
    syncTodoBadgesAndDashboard();

    const summary = document.querySelector("#submissionSummary");
    if (summary) {
        summary.innerHTML = `
            <span>待审阅：${counts.submitted || 0}</span>
            <span>已合格：${counts.approved || 0}</span>
            <span>需补充：${counts.rejected || 0}</span>
        `;
    }
    renderSubmissionRows();
}

function renderSubmissionRows() {
    const rows = document.querySelector("#submissionRows");
    if (!rows) return;
    if (!state.submissions.length) {
        rows.innerHTML = '<tr><td colspan="7">暂无匹配的报名材料。</td></tr>';
        return;
    }
    rows.innerHTML = state.submissions.map((item) => `
        <tr>
            <td><strong>${escapeHtml(item.display_name || item.username)}</strong><br><span class="field-note">${escapeHtml(item.company || "-")} · ${escapeHtml(item.phone || item.username)}</span></td>
            <td>${item.article_id ? `<a href="article.html?id=${item.article_id}" target="_blank" rel="noopener">${escapeHtml(item.article_title || item.project_name || `公告 #${item.article_id}`)}</a>` : escapeHtml(item.project_name || "-")}</td>
            <td><strong>${escapeHtml(item.original_name)}</strong><br><span class="field-note">${formatFileSize(item.file_size)} · IP ${escapeHtml(item.source_ip || "-")}</span></td>
            <td class="inquiry-message">${escapeHtml(item.note || "-")}${item.review_note ? `<br><span style="color:#9f2f2f;">反馈：${escapeHtml(item.review_note)}</span>` : ""}</td>
            <td><span class="status-pill ${item.status === "approved" ? "active" : (item.status === "rejected" ? "rejected" : "pending")}">${submissionStatusLabels[item.status] || item.status}</span></td>
            <td>${escapeHtml(formatDateTime(item.created_at))}</td>
            <td>
                <div class="inline-actions">
                    <a class="admin-btn light sm" href="/api/submissions/${item.id}/download">下载</a>
                    ${item.status !== "approved" ? `<button class="admin-btn success sm" type="button" data-approve-sub="${item.id}">合格</button>` : ""}
                    ${item.status !== "rejected" ? `<button class="admin-btn danger sm" type="button" data-reject-sub="${item.id}">需补充</button>` : ""}
                    <button class="admin-btn danger sm" type="button" data-delete-sub="${item.id}">删除</button>
                </div>
            </td>
        </tr>
    `).join("");
}

document.querySelector("#submissionArticleFilter").addEventListener("change", loadSubmissions);
document.querySelector("#submissionStatusFilter").addEventListener("change", loadSubmissions);
document.querySelector("#submissionSearch").addEventListener("input", loadSubmissions);
document.querySelector("#refreshSubmissionsBtn").addEventListener("click", loadSubmissions);

document.querySelector("#submissionRows").addEventListener("click", async (event) => {
    const message = document.querySelector("#submissionMessage");
    const approveId = event.target.dataset.approveSub;
    const rejectId = event.target.dataset.rejectSub;
    const deleteId = event.target.dataset.deleteSub;
    try {
        if (approveId) {
            await request(`/api/admin/submissions/${approveId}`, {
                method: "PUT",
                body: JSON.stringify({ status: "approved", review_note: "" }),
            });
            showMessage(message, "已标记该报名材料为合格。");
            await loadSubmissions();
            return;
        }
        if (rejectId) {
            const note = prompt("请输入需补充或修改的意见（会展示给提交人）：", "");
            if (note === null) return;
            await request(`/api/admin/submissions/${rejectId}`, {
                method: "PUT",
                body: JSON.stringify({ status: "rejected", review_note: note.trim() }),
            });
            showMessage(message, "已标记为需补充并保存反馈意见。");
            await loadSubmissions();
            return;
        }
        if (deleteId && confirm("确定删除这条报名材料及服务器文件吗？")) {
            await request(`/api/admin/submissions/${deleteId}`, { method: "DELETE" });
            showMessage(message, "报名材料已删除。");
            await loadSubmissions();
        }
    } catch (error) {
        showMessage(message, error.message, true);
    }
});

// ==================== 第三类：投标/拍卖客户审核与下载日志 ====================
async function loadMembers() {
    const status = document.querySelector("#memberStatusFilter")?.value || "";
    const params = new URLSearchParams();
    params.set("category", "client");
    if (status) params.set("status", status);
    const data = await request(`/api/admin/users?${params.toString()}`);
    state.members = data.users || [];
    const counts = data.counts || {};
    state.todoCounts.members = counts.pending || 0;
    syncTodoBadgesAndDashboard();

    const summary = document.querySelector("#memberSummary");
    if (summary) {
        summary.innerHTML = `
            <span>待审核客户：${counts.pending || 0}</span>
            <span>已通过客户：${counts.active || 0}</span>
            <span>已驳回：${counts.rejected || 0}</span>
            <span>已停用：${counts.disabled || 0}</span>
        `;
    }
    renderMemberRows();
}

function renderMemberRows() {
    const rows = document.querySelector("#memberRows");
    if (!rows) return;
    const kw = (document.querySelector("#memberKeywordSearch")?.value || "").trim().toLowerCase();
    const list = kw
        ? state.members.filter((u) => `${u.display_name || ""} ${u.company || ""} ${u.phone || ""} ${u.username || ""}`.toLowerCase().includes(kw))
        : state.members;
    if (!list.length) {
        rows.innerHTML = '<tr><td colspan="6">暂无匹配的投标/拍卖客户账号。</td></tr>';
        return;
    }
    rows.innerHTML = list.map((u) => `
        <tr>
            <td><strong>${escapeHtml(u.display_name || u.username)}</strong><br><span class="field-note">${escapeHtml(u.company || "-")}</span></td>
            <td>${escapeHtml(u.phone || u.username)}${u.phone && u.phone !== u.username ? `<br><span class="field-note">账号：${escapeHtml(u.username)}</span>` : ""}</td>
            <td><span class="status-pill">投标/拍卖客户</span></td>
            <td><span class="status-pill ${escapeHtml(u.status)}">${userStatusLabels[u.status] || u.status}</span>${u.review_note ? `<br><span class="field-note">备注：${escapeHtml(u.review_note)}</span>` : ""}</td>
            <td>${escapeHtml(formatDateTime(u.created_at))}</td>
            <td>
                <div class="inline-actions">
                    ${u.status !== "active" ? `<button class="admin-btn success sm" type="button" data-approve-user="${u.id}">通过</button>` : ""}
                    ${u.status === "pending" ? `<button class="admin-btn danger sm" type="button" data-reject-user="${u.id}">驳回</button>` : ""}
                    ${u.status === "active" ? `<button class="admin-btn light sm" type="button" data-disable-user="${u.id}">停用</button>` : ""}
                    <button class="admin-btn light sm" type="button" data-reset-user-pwd="${u.id}">重置密码</button>
                    <button class="admin-btn danger sm" type="button" data-delete-user="${u.id}">删除</button>
                </div>
            </td>
        </tr>
    `).join("");
}

async function loadDownloadLogs() {
    const data = await request("/api/admin/download-logs?limit=100");
    state.downloadLogs = data.logs || [];
    const rows = document.querySelector("#downloadLogRows");
    if (!rows) return;
    if (!state.downloadLogs.length) {
        rows.innerHTML = '<tr><td colspan="5">暂无文件下载记录。</td></tr>';
        return;
    }
    rows.innerHTML = state.downloadLogs.map((log) => `
        <tr>
            <td><strong>${escapeHtml(log.display_name || log.username)}</strong><br><span class="field-note">${escapeHtml(log.company || "-")}</span></td>
            <td>${escapeHtml(log.phone || log.username)}</td>
            <td><strong>${escapeHtml(log.material_title)}</strong><br><span class="field-note">${escapeHtml(log.original_name)}</span></td>
            <td>${escapeHtml(log.source_ip || "-")}</td>
            <td>${escapeHtml(formatDateTime(log.downloaded_at))}</td>
        </tr>
    `).join("");
}

document.querySelector("#memberStatusFilter").addEventListener("change", loadMembers);
document.querySelector("#memberKeywordSearch")?.addEventListener("input", renderMemberRows);
document.querySelector("#refreshMembersBtn").addEventListener("click", loadMembers);
document.querySelector("#refreshLogsBtn").addEventListener("click", loadDownloadLogs);

document.querySelector("#openCreateMemberModalBtn")?.addEventListener("click", () => {
    document.querySelector("#createMemberForm")?.reset();
    showMessage(document.querySelector("#createMemberModalMsg"), "");
    openModal("createMemberModal");
});

document.querySelector("#createMemberForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const modalMsg = document.querySelector("#createMemberModalMsg");
    const listMsg = document.querySelector("#memberMessage");
    try {
        await request("/api/admin/users", {
            method: "POST",
            body: JSON.stringify({
                user_category: "client",
                company: form.elements.company.value.trim(),
                display_name: form.elements.display_name.value.trim(),
                phone: form.elements.phone.value.trim(),
                password: form.elements.password.value,
            }),
        });
        form.reset();
        closeModal("createMemberModal");
        showMessage(listMsg, "客户账号已创建并直接启用。");
        await loadMembers();
    } catch (error) {
        showMessage(modalMsg, error.message, true);
    }
});

// ==================== 第二类：内部人员管理（仅第一类管理人员可见可操作） ====================
async function loadStaff() {
    if (!state.currentUser?.is_manager) return;
    const status = document.querySelector("#staffStatusFilter")?.value || "";
    const params = new URLSearchParams();
    params.set("category", "internal");
    if (status) params.set("status", status);
    const data = await request(`/api/admin/users?${params.toString()}`);
    state.staffList = data.users || [];
    state.soleManager = data.manager || null;
    const mgrNameEl = document.querySelector("#soleManagerName");
    if (mgrNameEl && data.manager?.username) {
        mgrNameEl.textContent = data.manager.username;
    }
    const counts = data.counts || {};
    const summary = document.querySelector("#staffSummary");
    if (summary) {
        summary.innerHTML = `
            <span>管理人员：1（唯一账号 ${escapeHtml(data.manager?.username || "zhongxin")}，不可新增）</span>
            <span>内部人员（正常启用）：${counts.active || 0}</span>
            <span>已停用：${counts.disabled || 0}</span>
        `;
    }
    renderStaffRows();
}

function renderStaffRows() {
    const rows = document.querySelector("#staffRows");
    if (!rows) return;
    const kw = (document.querySelector("#staffKeywordSearch")?.value || "").trim().toLowerCase();
    const list = kw
        ? state.staffList.filter((u) => `${u.display_name || ""} ${u.company || ""} ${u.phone || ""} ${u.username || ""}`.toLowerCase().includes(kw))
        : state.staffList;
    if (!list.length) {
        rows.innerHTML = '<tr><td colspan="7">暂无内部人员账号，点击右上角“+ 添加内部人员”新增。</td></tr>';
        return;
    }
    rows.innerHTML = list.map((u) => `
        <tr>
            <td><strong>${escapeHtml(u.display_name || u.username)}</strong><br><span class="field-note">${escapeHtml(u.company || "山东众信")}</span></td>
            <td><code>${escapeHtml(u.username)}</code></td>
            <td>${escapeHtml(u.phone || "-")}</td>
            <td><span class="status-pill active">内部人员</span></td>
            <td><span class="status-pill ${u.status === "active" ? "active" : "disabled"}">${u.status === "active" ? "正常启用" : "已停用"}</span></td>
            <td>${escapeHtml(formatDateTime(u.created_at))}</td>
            <td>
                <div class="inline-actions">
                    <button class="admin-btn light sm" type="button" data-edit-staff="${u.id}">编辑</button>
                    ${u.status === "active"
                        ? `<button class="admin-btn light sm" type="button" data-toggle-staff="${u.id}" data-next-status="disabled">停用</button>`
                        : `<button class="admin-btn success sm" type="button" data-toggle-staff="${u.id}" data-next-status="active">启用</button>`}
                    <button class="admin-btn light sm" type="button" data-reset-staff-pwd="${u.id}">重置密码</button>
                    <button class="admin-btn danger sm" type="button" data-delete-staff="${u.id}">删除</button>
                </div>
            </td>
        </tr>
    `).join("");
}

function openStaffModal(staff = null) {
    const form = document.querySelector("#staffForm");
    if (!form) return;
    form.reset();
    const titleEl = document.querySelector("#staffModalTitle");
    const pwdHint = document.querySelector("#staffPwdHint");
    if (staff) {
        form.elements.id.value = String(staff.id);
        form.elements.username.value = staff.username || "";
        form.elements.display_name.value = staff.display_name || "";
        form.elements.phone.value = staff.phone || "";
        form.elements.company.value = staff.company || "山东众信";
        form.elements.password.value = "";
        form.elements.password.required = false;
        form.elements.password.placeholder = "留空则保持原密码不变";
        if (titleEl) titleEl.textContent = `编辑内部人员：${staff.display_name || staff.username}`;
        if (pwdHint) pwdHint.textContent = "如需同时重置密码可直接填写新密码，不修改请留空。";
    } else {
        form.elements.id.value = "";
        form.elements.company.value = "山东众信";
        form.elements.password.required = true;
        form.elements.password.placeholder = "至少 8 位，同时包含字母和数字";
        if (titleEl) titleEl.textContent = "添加内部人员账号";
        if (pwdHint) pwdHint.textContent = "内部人员可使用登录账号（或所填手机号）进入管理后台。";
    }
    showMessage(document.querySelector("#staffModalMsg"), "");
    openModal("staffModal");
}

document.querySelector("#staffStatusFilter")?.addEventListener("change", loadStaff);
document.querySelector("#staffKeywordSearch")?.addEventListener("input", renderStaffRows);
document.querySelector("#refreshStaffBtn")?.addEventListener("click", loadStaff);
document.querySelector("#openCreateStaffModalBtn")?.addEventListener("click", () => openStaffModal(null));

document.querySelector("#staffForm")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const staffId = form.elements.id.value.trim();
    const modalMsg = document.querySelector("#staffModalMsg");
    const listMsg = document.querySelector("#staffMessage");
    const password = form.elements.password.value.trim();

    if (!staffId && !password) {
        showMessage(modalMsg, "请设置内部人员的初始密码。", true);
        return;
    }
    if (password && (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password))) {
        showMessage(modalMsg, "密码至少 8 位，并同时包含字母和数字。", true);
        return;
    }

    try {
        if (staffId) {
            const payload = {
                username: form.elements.username.value.trim(),
                display_name: form.elements.display_name.value.trim(),
                phone: form.elements.phone.value.trim(),
                company: form.elements.company.value.trim() || "山东众信",
            };
            if (password) {
                payload.new_password = password;
            }
            await request(`/api/admin/users/${staffId}`, {
                method: "PUT",
                body: JSON.stringify(payload),
            });
            showMessage(listMsg, "内部人员信息已更新。");
        } else {
            await request("/api/admin/users", {
                method: "POST",
                body: JSON.stringify({
                    user_category: "internal",
                    username: form.elements.username.value.trim(),
                    display_name: form.elements.display_name.value.trim(),
                    phone: form.elements.phone.value.trim(),
                    company: form.elements.company.value.trim() || "山东众信",
                    password,
                }),
            });
            showMessage(listMsg, "内部人员账号已添加并启用。");
        }
        form.reset();
        closeModal("staffModal");
        await loadStaff();
    } catch (error) {
        showMessage(modalMsg, error.message, true);
    }
});

document.querySelector("#staffRows")?.addEventListener("click", async (event) => {
    const msg = document.querySelector("#staffMessage");
    const editId = event.target.dataset.editStaff;
    const toggleId = event.target.dataset.toggleStaff;
    const resetPwdId = event.target.dataset.resetStaffPwd;
    const deleteId = event.target.dataset.deleteStaff;

    try {
        if (editId) {
            const target = state.staffList.find((u) => String(u.id) === String(editId));
            if (target) openStaffModal(target);
            return;
        }
        if (toggleId) {
            const nextStatus = event.target.dataset.nextStatus;
            if (nextStatus === "disabled" && !confirm("确定停用该内部人员账号吗？停用后对方将立即退出后台。")) {
                return;
            }
            await request(`/api/admin/users/${toggleId}`, {
                method: "PUT",
                body: JSON.stringify({ status: nextStatus }),
            });
            showMessage(msg, nextStatus === "active" ? "已恢复启用该内部人员账号。" : "已停用该内部人员账号。");
            await loadStaff();
            return;
        }
        if (resetPwdId) {
            const nextPwd = prompt("请输入新密码（至少 8 位，同时包含字母和数字）：");
            if (!nextPwd) return;
            await request(`/api/admin/users/${resetPwdId}`, {
                method: "PUT",
                body: JSON.stringify({ new_password: nextPwd.trim() }),
            });
            showMessage(msg, "内部人员密码已重置，对方旧会话已失效。");
            return;
        }
        if (deleteId && confirm("确定永久删除该内部人员账号吗？")) {
            await request(`/api/admin/users/${deleteId}`, { method: "DELETE" });
            showMessage(msg, "内部人员账号已删除。");
            await loadStaff();
        }
    } catch (error) {
        showMessage(msg, error.message, true);
    }
});

document.querySelector("#memberRows").addEventListener("click", async (event) => {
    const message = document.querySelector("#memberMessage");
    const approveId = event.target.dataset.approveUser;
    const rejectId = event.target.dataset.rejectUser;
    const disableId = event.target.dataset.disableUser;
    const resetPwdId = event.target.dataset.resetUserPwd;
    const deleteId = event.target.dataset.deleteUser;

    try {
        if (approveId) {
            await request(`/api/admin/users/${approveId}`, {
                method: "PUT",
                body: JSON.stringify({ status: "active", review_note: "" }),
            });
            showMessage(message, "审核已通过，该账号现可登录下载响应文件。");
            await loadMembers();
            return;
        }
        if (rejectId) {
            const note = prompt("请输入驳回原因（可选）：", "");
            if (note === null) return;
            await request(`/api/admin/users/${rejectId}`, {
                method: "PUT",
                body: JSON.stringify({ status: "rejected", review_note: note.trim() }),
            });
            showMessage(message, "已驳回该注册申请。");
            await loadMembers();
            return;
        }
        if (disableId && confirm("确定停用该账号吗？停用后对方将立即退出登录且无法下载文件。")) {
            await request(`/api/admin/users/${disableId}`, {
                method: "PUT",
                body: JSON.stringify({ status: "disabled" }),
            });
            showMessage(message, "账号已停用。");
            await loadMembers();
            return;
        }
        if (resetPwdId) {
            const nextPwd = prompt("请输入新密码（至少 8 位，同时包含字母和数字）：");
            if (!nextPwd) return;
            await request(`/api/admin/users/${resetPwdId}`, {
                method: "PUT",
                body: JSON.stringify({ new_password: nextPwd.trim() }),
            });
            showMessage(message, "密码已重置，对方旧会话已失效。");
            return;
        }
        if (deleteId && confirm("确定永久删除该账号吗？")) {
            await request(`/api/admin/users/${deleteId}`, { method: "DELETE" });
            showMessage(message, "账号已删除。");
            await loadMembers();
        }
    } catch (error) {
        showMessage(message, error.message, true);
    }
});

// ==================== 缴费与公告授权（3 Tab 分离 + 手动开通弹窗） ====================
function populatePaymentSelectors() {
    const artFilter = document.querySelector("#paymentArticleFilter");
    const accArtFilter = document.querySelector("#accessArticleFilter");
    const grantArt = document.querySelector("#grantArticleSelect");
    const grantUser = document.querySelector("#grantUserSelect");
    const candidates = state.articles.filter((a) => a.category === "auction" || a.category === "investment");
    const opts = candidates.map((a) =>
        `<option value="${a.id}">[${categoryLabels[a.category] || a.category}] ${escapeHtml(a.title)} (${formatDate(a.published_at)})</option>`
    ).join("");

    [artFilter, accArtFilter].forEach((sel) => {
        if (!sel) return;
        const prev = sel.value;
        sel.innerHTML = '<option value="">全部公告</option>' + opts;
        if (prev) sel.value = prev;
    });

    if (grantArt) {
        const prev = grantArt.value;
        grantArt.innerHTML = '<option value="">请选择公告</option>' + opts;
        if (prev) grantArt.value = prev;
    }
    if (grantUser) {
        const prev = grantUser.value;
        const activeMembers = state.members.filter((u) => u.status === "active");
        grantUser.innerHTML = '<option value="">请选择用户</option>' + activeMembers.map((u) =>
            `<option value="${u.id}">${escapeHtml(u.display_name || u.username)} · ${escapeHtml(u.company || "-")} (${escapeHtml(u.phone || u.username)})</option>`
        ).join("");
        if (prev) grantUser.value = prev;
    }
}

async function loadPaymentSettings() {
    const data = await request("/api/admin/payment-settings");
    const form = document.querySelector("#paymentSettingsForm");
    if (!form || !data.settings) return;
    form.elements.default_fee_amount.value = data.settings.default_fee_amount || "";
    form.elements.default_fee_note.value = data.settings.default_fee_note || "";
    form.elements.payment_qr_image.value = data.settings.payment_qr_image || "";
}

async function loadPayments() {
    const params = new URLSearchParams();
    const aid = document.querySelector("#paymentArticleFilter")?.value || "";
    const st = document.querySelector("#paymentStatusFilter")?.value || "";
    const q = (document.querySelector("#paymentSearch")?.value || "").trim();
    if (aid) params.set("article_id", aid);
    if (st) params.set("status", st);
    if (q) params.set("q", q);
    const data = await request(`/api/admin/payments?${params.toString()}`);
    state.payments = data.payments || [];
    const counts = data.counts || {};
    state.todoCounts.payments = counts.pending || 0;
    syncTodoBadgesAndDashboard();

    const summary = document.querySelector("#paymentSummary");
    if (summary) {
        summary.innerHTML = `
            <span>待核销：${counts.pending || 0}</span>
            <span>已确认开通：${counts.paid || 0}</span>
            <span>已驳回：${counts.rejected || 0}</span>
        `;
    }
    renderPaymentRows();
}

function renderPaymentRows() {
    const rows = document.querySelector("#paymentRows");
    if (!rows) return;
    if (!state.payments.length) {
        rows.innerHTML = '<tr><td colspan="7">暂无缴费凭证记录。</td></tr>';
        return;
    }
    rows.innerHTML = state.payments.map((item) => `
        <tr>
            <td><strong>${escapeHtml(item.display_name || item.username)}</strong><br><span class="field-note">${escapeHtml(item.company || "-")} · ${escapeHtml(item.phone || item.username)}</span></td>
            <td><a href="article.html?id=${item.article_id}" target="_blank" rel="noopener">${escapeHtml(item.article_title || `公告 #${item.article_id}`)}</a></td>
            <td><code>${escapeHtml(item.order_no)}</code>${item.amount ? `<br><span class="field-note">金额：¥ ${escapeHtml(item.amount)}</span>` : ""}</td>
            <td class="inquiry-message">
                ${escapeHtml(item.payer_note || "-")}
                ${item.receipt_original_name ? `<br><a href="/api/payments/${item.id}/receipt" target="_blank" rel="noopener">查看凭证：${escapeHtml(item.receipt_original_name)}</a>` : ""}
                ${item.review_note ? `<br><span style="color:#9f2f2f;">审核意见：${escapeHtml(item.review_note)}</span>` : ""}
            </td>
            <td><span class="status-pill ${item.status === "paid" ? "active" : (item.status === "rejected" ? "rejected" : "pending")}">${paymentStatusLabels[item.status] || item.status}</span></td>
            <td>${escapeHtml(formatDateTime(item.created_at))}</td>
            <td>
                <div class="inline-actions">
                    ${item.status !== "paid" ? `<button class="admin-btn success sm" type="button" data-approve-pay="${item.id}">确认收款并开通</button>` : ""}
                    ${item.status === "pending" ? `<button class="admin-btn danger sm" type="button" data-reject-pay="${item.id}">驳回</button>` : ""}
                    <button class="admin-btn danger sm" type="button" data-delete-pay="${item.id}">删除</button>
                </div>
            </td>
        </tr>
    `).join("");
}

async function loadAccessList() {
    const params = new URLSearchParams();
    const aid = document.querySelector("#accessArticleFilter")?.value || "";
    const q = (document.querySelector("#accessSearch")?.value || "").trim();
    if (aid) params.set("article_id", aid);
    if (q) params.set("q", q);
    const data = await request(`/api/admin/article-access?${params.toString()}`);
    state.accessList = data.access_list || [];
    const rows = document.querySelector("#accessRows");
    if (!rows) return;
    if (!state.accessList.length) {
        rows.innerHTML = '<tr><td colspan="5">暂无已开通的公告授权记录。</td></tr>';
        return;
    }
    rows.innerHTML = state.accessList.map((item) => `
        <tr>
            <td><strong>${escapeHtml(item.display_name || item.username)}</strong><br><span class="field-note">${escapeHtml(item.company || "-")} · ${escapeHtml(item.phone || item.username)}</span></td>
            <td><a href="article.html?id=${item.article_id}" target="_blank" rel="noopener">${escapeHtml(item.article_title || `公告 #${item.article_id}`)}</a></td>
            <td><span class="status-pill active">${item.source === "manual" ? "手动开通" : (item.source === "receipt" ? "凭证核销" : item.source)}</span>${item.note ? `<br><span class="field-note">${escapeHtml(item.note)}</span>` : ""}</td>
            <td>${escapeHtml(formatDateTime(item.created_at))}<br><span class="field-note">操作人：${escapeHtml(item.granted_by || "-")}</span></td>
            <td><button class="admin-btn danger sm" type="button" data-revoke-access="${item.id}">撤销授权</button></td>
        </tr>
    `).join("");
}

document.querySelector("#paymentSettingsForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const msg = document.querySelector("#paymentSettingsMsg");
    try {
        await request("/api/admin/payment-settings", {
            method: "PUT",
            body: JSON.stringify({
                default_fee_amount: form.elements.default_fee_amount.value.trim(),
                default_fee_note: form.elements.default_fee_note.value.trim(),
                payment_qr_image: form.elements.payment_qr_image.value.trim(),
            }),
        });
        showMessage(msg, "默认收款配置已保存。");
    } catch (error) {
        showMessage(msg, error.message, true);
    }
});

document.querySelector("#paymentQrUpload").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const msg = document.querySelector("#paymentSettingsMsg");
    showMessage(msg, "收款码上传中...");
    try {
        const path = await uploadImageFile(file, { maxWidth: 800 });
        document.querySelector("#paymentSettingsForm").elements.payment_qr_image.value = path;
        showMessage(msg, `收款码已上传：${path}，请点击“保存收款配置”生效。`);
    } catch (error) {
        showMessage(msg, error.message, true);
    } finally {
        event.target.value = "";
    }
});

document.querySelector("#paymentArticleFilter").addEventListener("change", loadPayments);
document.querySelector("#paymentStatusFilter").addEventListener("change", loadPayments);
document.querySelector("#paymentSearch").addEventListener("input", loadPayments);
document.querySelector("#refreshPaymentsBtn").addEventListener("click", loadPayments);

document.querySelector("#accessArticleFilter")?.addEventListener("change", loadAccessList);
document.querySelector("#accessSearch")?.addEventListener("input", loadAccessList);
document.querySelector("#refreshAccessBtn")?.addEventListener("click", loadAccessList);

document.querySelector("#openManualGrantModalBtn")?.addEventListener("click", async () => {
    await Promise.all([loadArticles(), loadMembers()]).then(populatePaymentSelectors).catch(() => {});
    showMessage(document.querySelector("#grantModalMessage"), "");
    openModal("manualGrantModal");
});

document.querySelector("#paymentRows").addEventListener("click", async (event) => {
    const msg = document.querySelector("#paymentMessage");
    const approveId = event.target.dataset.approvePay;
    const rejectId = event.target.dataset.rejectPay;
    const deleteId = event.target.dataset.deletePay;
    try {
        if (approveId) {
            await request(`/api/admin/payments/${approveId}`, {
                method: "PUT",
                body: JSON.stringify({ status: "paid", review_note: "" }),
            });
            showMessage(msg, "已确认收款，该用户的本公告竞买文件下载权限已立即开通。");
            await Promise.all([loadPayments(), loadAccessList()]);
            return;
        }
        if (rejectId) {
            const note = prompt("请输入驳回原因（会展示给提交人）：", "未核对到对应到账记录，请核对后重新上传");
            if (note === null) return;
            await request(`/api/admin/payments/${rejectId}`, {
                method: "PUT",
                body: JSON.stringify({ status: "rejected", review_note: note.trim() }),
            });
            showMessage(msg, "已驳回该付款凭证。");
            await loadPayments();
            return;
        }
        if (deleteId && confirm("确定删除这条缴费记录吗？（已开通的授权请在“已开通授权名单”中撤销）")) {
            await request(`/api/admin/payments/${deleteId}`, { method: "DELETE" });
            showMessage(msg, "缴费记录已删除。");
            await loadPayments();
        }
    } catch (error) {
        showMessage(msg, error.message, true);
    }
});

document.querySelector("#manualGrantForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const modalMsg = document.querySelector("#grantModalMessage");
    const listMsg = document.querySelector("#grantMessage");
    try {
        await request("/api/admin/article-access", {
            method: "POST",
            body: JSON.stringify({
                user_id: Number(form.elements.user_id.value),
                article_id: Number(form.elements.article_id.value),
                note: form.elements.note.value.trim(),
            }),
        });
        form.elements.note.value = "";
        closeModal("manualGrantModal");
        showMessage(listMsg, "已为该用户手动开通所选公告的竞买文件下载权限。");
        await loadAccessList();
    } catch (error) {
        showMessage(modalMsg, error.message, true);
    }
});

document.querySelector("#accessRows").addEventListener("click", async (event) => {
    const accessId = event.target.dataset.revokeAccess;
    if (!accessId || !confirm("确定撤销该用户对此公告的竞买文件下载权限吗？")) return;
    const msg = document.querySelector("#grantMessage");
    try {
        await request(`/api/admin/article-access/${accessId}`, { method: "DELETE" });
        showMessage(msg, "已撤销下载权限。");
        await loadAccessList();
    } catch (error) {
        showMessage(msg, error.message, true);
    }
});

// ==================== 房地产评估报告中心（列表页 / 独立整页编辑 / 独立证照库 + 估价师弹窗） ====================
const REPORT_ATT_GROUPS = ["site_photos", "client_license", "property_certs", "purchase_contracts"];
const CN_YEAR_DIGITS = { "0": "0", "1": "一", "2": "二", "3": "三", "4": "四", "5": "五", "6": "六", "7": "七", "8": "八", "9": "九" };

function intToCnUnder100(num) {
    const ones = ["", "一", "二", "三", "四", "五", "六", "七", "八", "九"];
    if (num <= 0) return "0";
    if (num < 10) return ones[num];
    if (num === 10) return "十";
    if (num < 20) return "十" + ones[num % 10];
    return ones[Math.floor(num / 10)] + "十" + ones[num % 10];
}

function formatIsoDateCn(isoStr) {
    const m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec((isoStr || "").trim());
    if (!m) return "—";
    return `${Number(m[1])}年${Number(m[2])}月${Number(m[3])}日`;
}

function formatIsoDateUpper(isoStr) {
    const m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec((isoStr || "").trim());
    if (!m) return "—";
    const y = m[1].split("").map((ch) => CN_YEAR_DIGITS[ch] || ch).join("");
    const mo = intToCnUnder100(Number(m[2]));
    const d = intToCnUnder100(Number(m[3]));
    return `${y}年${mo}月${d}日`;
}

function normalizeSeqJs(raw) {
    const s = String(raw || "").trim();
    if (!s) return "001";
    if (/^\d+$/.test(s) && s.length < 3) return s.padStart(3, "0");
    return s;
}

function buildReportNoJs(year, seq) {
    const y = String(year || new Date().getFullYear()).trim();
    const s = normalizeSeqJs(seq);
    return `鲁众信房估字[${y}]第（${s}）号`;
}

function updateReportHeaderPreviews() {
    const form = document.querySelector("#reportBuilderForm");
    if (!form) return;
    const year = form.elements.report_year.value.trim();
    const seq = form.elements.report_seq.value.trim();
    if (!state.reportNoCustom) {
        form.elements.report_no.value = buildReportNoJs(year, seq);
    }
    const badge = document.querySelector("#reportLiveNoBadge");
    if (badge) {
        badge.textContent = form.elements.report_no.value.trim() || buildReportNoJs(year, seq);
    }

    const surveyVal = form.elements.survey_date.value;
    const issueVal = form.elements.issue_date.value;
    const sCn = formatIsoDateCn(surveyVal);
    const iCn = formatIsoDateCn(issueVal);
    const iUpper = formatIsoDateUpper(issueVal);
    const period = (sCn !== "—" && iCn !== "—") ? `${sCn}至${iCn}` : "—";
    const bar = document.querySelector("#reportDatePreviewBar");
    if (bar) {
        bar.textContent = `价值时点：${sCn} ｜ 封面及落款日期：${iUpper} ｜ 报告有效期起算：${iCn} ｜ 估价作业期：${period}`;
    }
}

function calcRowAnnualRent(areaVal, priceVal, roundingMode) {
    const area = Number(areaVal);
    const price = Number(priceVal);
    if (!Number.isFinite(area) || !Number.isFinite(price) || area <= 0 || price <= 0) return 0;
    const raw = Number((area * price * 365).toFixed(6));
    if (roundingMode === "ceil") return Math.ceil(raw - 1e-9);
    return Math.floor(raw + 0.5 + 1e-9);
}

function updateReportItemTotals() {
    const container = document.querySelector("#reportItemsBody");
    if (!container) return;
    const cards = Array.from(container.querySelectorAll(".report-item-card"));
    let totalArea = 0;
    let totalRent = 0;
    cards.forEach((card, idx) => {
        const seqCell = card.querySelector(".item-seq-cell");
        if (seqCell) seqCell.textContent = `估价对象 #${idx + 1}`;
        const area = parseFloat(card.querySelector('[data-item-field="area"]')?.value || "0");
        const rent = parseFloat(card.querySelector('[data-item-field="annual_rent"]')?.value || "0");
        if (Number.isFinite(area)) totalArea += area;
        if (Number.isFinite(rent)) totalRent += rent;
    });
    const areaCell = document.querySelector("#reportTotalAreaCell");
    const rentCell = document.querySelector("#reportTotalRentCell");
    if (areaCell) areaCell.textContent = `${totalArea.toFixed(2)} ㎡`;
    if (rentCell) {
        const rentText = Number.isInteger(totalRent) ? String(totalRent) : totalRent.toFixed(2);
        rentCell.textContent = `${rentText} 元/年`;
    }
}

function autoResizeItemTextarea(el) {
    if (!el) return;
    el.style.height = "auto";
    if (el.scrollHeight > 0) {
        el.style.height = `${Math.max(54, el.scrollHeight + 2)}px`;
    }
}

function refreshAllReportItemTextareaHeights() {
    document.querySelectorAll("#reportItemsBody textarea.auto-grow-cell").forEach(autoResizeItemTextarea);
}

function addReportItemRow(item = {}) {
    const container = document.querySelector("#reportItemsBody");
    if (!container) return;
    const card = document.createElement("div");
    card.className = "report-item-card";
    card.dataset.manualRent = item.manual_rent ? "1" : "0";
    card.innerHTML = `
        <div class="report-item-card-head">
            <span class="report-item-badge"><span class="item-seq-cell">估价对象 #1</span></span>
            <button type="button" class="admin-btn danger sm" data-remove-report-item="1" style="padding:4px 10px;font-size:12px;">删除此项</button>
        </div>
        <div class="report-item-row-top">
            <div class="report-item-field">
                <span class="report-item-field-label">项目简称 / 房号</span>
                <input type="text" data-item-field="name" value="${escapeHtml(item.name || "")}" placeholder="如：国运花苑7号楼301室">
            </div>
            <div class="report-item-field">
                <span class="report-item-field-label">
                    <span>不动产权证号</span>
                    <button type="button" class="mini-link-btn" data-fill-nocert="1">填“暂未办证”</button>
                </span>
                <input type="text" data-item-field="cert_no" value="${escapeHtml(item.cert_no || "")}" placeholder="如：鲁（2024）枣庄市不动产权第...号">
            </div>
            <div class="report-item-field">
                <span class="report-item-field-label">结构</span>
                <input type="text" data-item-field="structure" value="${escapeHtml(item.structure || "钢混")}">
            </div>
            <div class="report-item-field">
                <span class="report-item-field-label">规划用途</span>
                <input type="text" data-item-field="usage" value="${escapeHtml(item.usage || "商业")}">
            </div>
            <div class="report-item-field">
                <span class="report-item-field-label">所在层 / 总层数</span>
                <input type="text" data-item-field="floors" value="${escapeHtml(item.floors || "")}" placeholder="如：3/29 或 1-2/29">
            </div>
        </div>
        <div class="report-item-row-mid">
            <div class="report-item-field">
                <span class="report-item-field-label">建筑面积 (㎡)</span>
                <input type="number" step="0.01" min="0" data-item-field="area" value="${item.area !== undefined && item.area !== "" ? escapeHtml(String(item.area)) : ""}" placeholder="0.00">
            </div>
            <div class="report-item-field">
                <span class="report-item-field-label">评估单价 (元/天·㎡)</span>
                <input type="number" step="0.0001" min="0" data-item-field="unit_price" value="${item.unit_price !== undefined && item.unit_price !== "" ? escapeHtml(String(item.unit_price)) : ""}" placeholder="0.25">
            </div>
            <div class="report-item-field">
                <span class="report-item-field-label">评估年租金 (元/年)</span>
                <input type="number" step="1" min="0" class="rent-highlight" data-item-field="annual_rent" value="${item.annual_rent !== undefined && item.annual_rent !== "" ? escapeHtml(String(item.annual_rent)) : ""}" placeholder="自动计算，可手改">
            </div>
            <div class="report-item-field">
                <span class="report-item-field-label">表内备注（选填）</span>
                <input type="text" data-item-field="remark" value="${escapeHtml(item.remark || "")}" placeholder="显示在结果表备注列，可留空">
            </div>
        </div>
        <div class="report-item-field">
            <span class="report-item-field-label">基本状况</span>
            <textarea rows="2" class="auto-grow-cell" data-item-field="interior_note" placeholder="录入室内装修、地面吊顶、电梯/楼梯通达及临街状况等（一键生成查勘描述初稿时自动带入）">${escapeHtml(item.interior_note || "")}</textarea>
        </div>
    `;
    container.appendChild(card);

    if ((item.annual_rent === undefined || item.annual_rent === "") && item.area && item.unit_price) {
        const mode = document.querySelector("#reportRoundingMode")?.value || "round";
        card.querySelector('[data-item-field="annual_rent"]').value = String(
            calcRowAnnualRent(item.area, item.unit_price, mode)
        );
    }
    updateReportItemTotals();
    requestAnimationFrame(() => {
        card.querySelectorAll("textarea.auto-grow-cell").forEach(autoResizeItemTextarea);
    });
}

function collectReportItemsFromTable() {
    const container = document.querySelector("#reportItemsBody");
    if (!container) return [];
    return Array.from(container.querySelectorAll(".report-item-card")).map((card) => ({
        name: card.querySelector('[data-item-field="name"]').value.trim(),
        cert_no: card.querySelector('[data-item-field="cert_no"]').value.trim(),
        structure: card.querySelector('[data-item-field="structure"]').value.trim() || "钢混",
        usage: card.querySelector('[data-item-field="usage"]').value.trim() || "商业",
        floors: card.querySelector('[data-item-field="floors"]').value.trim(),
        area: card.querySelector('[data-item-field="area"]').value.trim() || "0",
        unit_price: card.querySelector('[data-item-field="unit_price"]').value.trim() || "0",
        annual_rent: card.querySelector('[data-item-field="annual_rent"]').value.trim(),
        manual_rent: card.dataset.manualRent === "1",
        interior_note: card.querySelector('[data-item-field="interior_note"]').value.trim(),
        remark: card.querySelector('[data-item-field="remark"]').value.trim(),
    }));
}

function renderReportAttachmentGroup(group) {
    const listEl = document.querySelector(`[data-att-list="${group}"]`);
    const countEl = document.querySelector(`[data-att-count="${group}"]`);
    const items = state.reportAttachments[group] || [];
    if (countEl) countEl.textContent = `${items.length} 张`;
    if (!listEl) return;
    if (!items.length) {
        listEl.innerHTML = "";
        return;
    }
    listEl.innerHTML = items.map((entry, idx) => `
        <div class="report-thumb-item">
            <a href="${escapeHtml(entry.url)}" target="_blank" rel="noopener" title="点击查看大图">
                <img src="${escapeHtml(entry.url)}" alt="${escapeHtml(entry.original_name)}">
            </a>
            <div class="report-thumb-name" title="${escapeHtml(entry.original_name)}">${idx + 1}. ${escapeHtml(entry.original_name)}</div>
            <div class="report-thumb-actions">
                <button type="button" data-att-move="-1" data-att-grp="${group}" data-att-idx="${idx}" ${idx === 0 ? "disabled" : ""} title="前移">←</button>
                <button type="button" data-att-move="1" data-att-grp="${group}" data-att-idx="${idx}" ${idx === items.length - 1 ? "disabled" : ""} title="后移">→</button>
                <button type="button" class="rm" data-att-rm="1" data-att-grp="${group}" data-att-idx="${idx}" title="移除">×</button>
            </div>
        </div>
    `).join("");
}

function renderAllReportAttachmentGroups() {
    REPORT_ATT_GROUPS.forEach(renderReportAttachmentGroup);
}

async function uploadReportAttachmentFiles(group, fileList) {
    const files = Array.from(fileList || []).filter((f) => f && f.type.startsWith("image/"));
    if (!files.length) return;
    const statusEl = document.querySelector(`[data-att-status="${group}"]`);

    try {
        for (let i = 0; i < files.length; i += 1) {
            if (statusEl) {
                statusEl.textContent = `正在压缩并上传图片 (${i + 1}/${files.length})：${files[i].name} ...`;
            }
            const normalized = await normalizeImageFile(files[i], 1800);
            const fd = new FormData();
            fd.append("files", normalized, files[i].name);
            const resp = await fetch("/api/admin/report-files", {
                method: "POST",
                body: fd,
                credentials: "same-origin",
            });
            const data = await resp.json();
            if (!resp.ok || data.ok === false) {
                throw new Error(data.message || "图片上传失败");
            }
            if (Array.isArray(data.files)) {
                state.reportAttachments[group].push(...data.files);
            }
            renderReportAttachmentGroup(group);
        }
        if (statusEl) {
            statusEl.textContent = `已成功上传 ${files.length} 张图片（当前共 ${state.reportAttachments[group].length} 张）。`;
        }
    } catch (error) {
        if (statusEl) statusEl.textContent = `上传出错：${error.message}`;
        showMessage(document.querySelector("#reportFormMessage"), error.message, true);
    }
}

function renderReportAppraiserCheckboxes(selectedIds = null) {
    const wrap = document.querySelector("#reportAppraiserCheckList");
    if (!wrap) return;
    const activeAps = (state.reportPresets.appraisers || []).filter((ap) => ap.status === "active");
    if (!activeAps.length) {
        wrap.innerHTML = '<span class="field-note">暂无可用注册估价师，请点击右上方“+ 新增/维护估价师”添加。</span>';
        return;
    }
    let chosenSet;
    if (Array.isArray(selectedIds) && selectedIds.length) {
        chosenSet = new Set(selectedIds.map(Number));
    } else if (selectedIds === null) {
        const currentChecked = Array.from(wrap.querySelectorAll('input[type="checkbox"]:checked')).map((el) => Number(el.value));
        chosenSet = currentChecked.length ? new Set(currentChecked) : new Set(activeAps.slice(0, 2).map((a) => a.id));
    } else {
        chosenSet = new Set(activeAps.slice(0, 2).map((a) => a.id));
    }

    wrap.innerHTML = activeAps.map((ap) => `
        <label class="appraiser-chip">
            <input type="checkbox" name="appraiser_id" value="${ap.id}" ${chosenSet.has(ap.id) ? "checked" : ""}>
            <span>${escapeHtml(ap.name)}（${escapeHtml(ap.reg_no)}）${ap.cert_url ? "" : " [未传证书]"}</span>
        </label>
    `).join("");
}

function renderReportPresetForms() {
    const org = state.reportPresets.org || {};
    const orgForm = document.querySelector("#reportOrgPresetForm");
    if (orgForm) {
        ["org_name", "org_phone", "org_address", "org_credit_code", "org_legal_rep", "org_grade", "org_cert_no", "org_valid_from", "org_valid_to"].forEach((k) => {
            if (orgForm.elements[k]) orgForm.elements[k].value = org[k] || "";
        });
        const licImg = document.querySelector("#orgLicensePreview");
        if (licImg) {
            if (org.org_license_url) {
                licImg.src = org.org_license_url;
                licImg.classList.remove("hidden");
            } else {
                licImg.classList.add("hidden");
            }
        }
        const qualImg = document.querySelector("#orgQualPreview");
        if (qualImg) {
            if (org.org_qual_url) {
                qualImg.src = org.org_qual_url;
                qualImg.classList.remove("hidden");
            } else {
                qualImg.classList.add("hidden");
            }
        }
    }

    const apRows = document.querySelector("#reportAppraiserRows");
    if (apRows) {
        const list = state.reportPresets.appraisers || [];
        if (!list.length) {
            apRows.innerHTML = '<tr><td colspan="5">暂无估价师记录，点击右上角“+ 新增注册估价师”添加。</td></tr>';
        } else {
            apRows.innerHTML = list.map((ap) => `
                <tr>
                    <td><strong>${escapeHtml(ap.name)}</strong></td>
                    <td><code>${escapeHtml(ap.reg_no)}</code></td>
                    <td>${ap.cert_url ? `<a href="${escapeHtml(ap.cert_url)}" target="_blank" rel="noopener"><img class="preset-cert-preview" src="${escapeHtml(ap.cert_url)}" alt="${escapeHtml(ap.name)}"></a>` : '<span class="field-note">未上传证书</span>'}</td>
                    <td><span class="status-pill ${ap.status === "active" ? "active" : "disabled"}">${ap.status === "active" ? "启用" : "停用"}</span> · 排序 ${ap.sort_order}</td>
                    <td>
                        <div class="inline-actions">
                            <button type="button" class="admin-btn light sm" data-edit-appraiser="${ap.id}">编辑 / 换证</button>
                            <button type="button" class="admin-btn danger sm" data-delete-appraiser="${ap.id}">删除</button>
                        </div>
                    </td>
                </tr>
            `).join("");
        }
    }
}

async function loadReportPresets() {
    const data = await request("/api/admin/report-presets");
    state.reportPresets = {
        templates: data.templates || [],
        org: data.org || {},
        appraisers: data.appraisers || [],
    };
    state.reportPresetsLoaded = true;
    const tplSelect = document.querySelector('#reportBuilderForm select[name="template_type"]');
    if (tplSelect && state.reportPresets.templates.length) {
        const prev = tplSelect.value;
        tplSelect.innerHTML = state.reportPresets.templates.map((t) =>
            `<option value="${escapeHtml(t.code)}">${escapeHtml(t.name)}</option>`
        ).join("");
        if (prev) tplSelect.value = prev;
    }
    renderReportPresetForms();
    renderReportAppraiserCheckboxes(null);
}

async function loadReportList() {
    const q = (document.querySelector("#reportHistorySearch")?.value || "").trim();
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    const data = await request(`/api/admin/reports?${params.toString()}`);
    state.reports = data.reports || [];
    state.reportNextSeq = data.next_seq || "001";
    state.reportCurrentYear = data.current_year || String(new Date().getFullYear());
    renderReportHistoryRows();
    renderDashboardReports();
}

function renderReportHistoryRows() {
    const tbody = document.querySelector("#reportHistoryRows");
    if (!tbody) return;
    if (!state.reports.length) {
        tbody.innerHTML = '<tr><td colspan="5">暂无已保存的评估报告记录，点击右上角“+ 新建评估报告”创建第一份报告。</td></tr>';
        return;
    }
    tbody.innerHTML = state.reports.map((r) => `
        <tr>
            <td><strong>${escapeHtml(r.report_no)}</strong></td>
            <td>
                <strong>${escapeHtml(r.project_name)}</strong>
                <br><span class="field-note">委托人：${escapeHtml(r.client_name || "-")} ｜ 查勘日：${escapeHtml(r.survey_date || "-")}</span>
            </td>
            <td>
                ${r.item_count || 0} 处房产
                <br><span class="field-note">总面积：${escapeHtml(r.total_area)} ㎡ ｜ 年租金：¥ ${escapeHtml(r.total_rent)}</span>
            </td>
            <td>${escapeHtml(formatDateTime(r.updated_at))}</td>
            <td>
                <div class="inline-actions">
                    <a class="admin-btn success sm" href="/api/admin/reports/${r.id}/export.docx">下载 Word</a>
                    <button class="admin-btn light sm" type="button" data-edit-report="${r.id}">编辑</button>
                    <button class="admin-btn light sm" type="button" data-copy-report="${r.id}">复制新建</button>
                    <button class="admin-btn danger sm" type="button" data-delete-report="${r.id}">删除</button>
                </div>
            </td>
        </tr>
    `).join("");
}

function renderDashboardReports() {
    const box = document.querySelector("#dashboardReportsList");
    if (!box) return;
    const latest = state.reports.slice(0, 5);
    if (!latest.length) {
        box.innerHTML = '<p class="field-note">暂无评估报告记录。</p>';
        return;
    }
    box.innerHTML = `
        <table class="article-table">
            <thead><tr><th>报告编号 / 项目</th><th>年租金</th><th>操作</th></tr></thead>
            <tbody>
                ${latest.map((r) => `
                    <tr>
                        <td>
                            <a href="javascript:void(0)" data-dash-edit-report="${r.id}" style="color:var(--navy);font-weight:700;">${escapeHtml(r.report_no)}</a>
                            <br><span class="field-note">${escapeHtml(r.client_name || r.project_name)}</span>
                        </td>
                        <td>¥ ${escapeHtml(r.total_rent)}<br><span class="field-note">${escapeHtml(r.total_area)} ㎡</span></td>
                        <td><a class="admin-btn success sm" href="/api/admin/reports/${r.id}/export.docx">下载 Word</a></td>
                    </tr>
                `).join("")}
            </tbody>
        </table>
    `;
}

document.querySelector("#dashboardReportsList")?.addEventListener("click", async (event) => {
    const editId = event.target.dataset.dashEditReport;
    if (editId) {
        try {
            if (!state.reportPresetsLoaded) await loadReportPresets();
            const data = await request(`/api/admin/reports/${editId}`);
            fillReportBuilderForm(data.report, false);
            switchView("report_editor");
        } catch (_) {}
    }
});

function resetReportBuilderForm() {
    const form = document.querySelector("#reportBuilderForm");
    if (!form) return;
    form.reset();
    form.elements.id.value = "";
    state.reportNoCustom = false;
    const today = new Date().toISOString().slice(0, 10);
    form.elements.report_year.value = state.reportCurrentYear || String(new Date().getFullYear());
    form.elements.report_seq.value = state.reportNextSeq || "001";
    form.elements.purpose.value = "为委托方确定房地产出租租金价格提供参考依据。";
    form.elements.survey_date.value = today;
    form.elements.issue_date.value = today;
    form.elements.rounding_mode.value = "round";
    form.elements.property_attr.value = "小区配套商业";
    form.elements.land_mode.value = "出让";
    form.elements.land_usage.value = "商服用地";

    const tbody = document.querySelector("#reportItemsBody");
    if (tbody) tbody.innerHTML = "";
    addReportItemRow({});

    state.reportAttachments = {
        site_photos: [],
        client_license: [],
        property_certs: [],
        purchase_contracts: [],
    };
    renderAllReportAttachmentGroups();
    renderReportAppraiserCheckboxes([]);
    updateReportHeaderPreviews();
    const titleEl = document.querySelector("#reportFormModeTitle");
    if (titleEl) titleEl.textContent = "新建评估报告";
    showMessage(document.querySelector("#reportFormMessage"), "");
}

async function openNewReportEditor() {
    if (!state.reportPresetsLoaded) {
        await loadReportPresets().catch(() => {});
    }
    await loadReportList().catch(() => {});
    resetReportBuilderForm();
    switchView("report_editor");
}

function fillReportBuilderForm(rep, isCopy = false) {
    const form = document.querySelector("#reportBuilderForm");
    if (!form) return;
    form.reset();
    form.elements.id.value = isCopy ? "" : String(rep.id || "");
    form.elements.template_type.value = rep.template_type || "rent_comparison";
    form.elements.report_year.value = isCopy ? (state.reportCurrentYear || rep.report_year) : (rep.report_year || "");
    form.elements.report_seq.value = isCopy ? (state.reportNextSeq || "001") : (rep.report_seq || "");
    state.reportNoCustom = false;
    if (!isCopy && rep.report_no && rep.report_no !== buildReportNoJs(rep.report_year, rep.report_seq)) {
        state.reportNoCustom = true;
        form.elements.report_no.value = rep.report_no;
    }
    form.elements.client_name.value = rep.client_name || "";
    form.elements.location_brief.value = rep.location_brief || "";
    form.elements.project_name.value = rep.project_name || "";
    form.elements.purpose.value = rep.purpose || "为委托方确定房地产出租租金价格提供参考依据。";
    form.elements.survey_date.value = rep.survey_date || new Date().toISOString().slice(0, 10);
    form.elements.issue_date.value = rep.issue_date || new Date().toISOString().slice(0, 10);
    form.elements.rounding_mode.value = rep.rounding_mode || "round";
    form.elements.build_year.value = rep.build_year || "";
    form.elements.property_attr.value = rep.property_attr || "小区配套商业";
    form.elements.land_mode.value = rep.land_mode || "出让";
    form.elements.land_usage.value = rep.land_usage || "商服用地";

    const desc = rep.descriptions || {};
    ["desc_location", "desc_physical_basic", "desc_physical_maint", "desc_physical_facility", "desc_rights", "desc_summary"].forEach((k) => {
        if (form.elements[k]) form.elements[k].value = desc[k] || "";
    });

    const tbody = document.querySelector("#reportItemsBody");
    if (tbody) tbody.innerHTML = "";
    const items = Array.isArray(rep.items) && rep.items.length ? rep.items : [{}];
    items.forEach((it) => addReportItemRow(it));

    state.reportAttachments = {
        site_photos: [...((rep.attachments && rep.attachments.site_photos) || [])],
        client_license: [...((rep.attachments && rep.attachments.client_license) || [])],
        property_certs: [...((rep.attachments && rep.attachments.property_certs) || [])],
        purchase_contracts: [...((rep.attachments && rep.attachments.purchase_contracts) || [])],
    };
    renderAllReportAttachmentGroups();
    renderReportAppraiserCheckboxes(rep.appraiser_ids || []);
    updateReportHeaderPreviews();

    const titleEl = document.querySelector("#reportFormModeTitle");
    if (titleEl) {
        titleEl.textContent = isCopy
            ? `复制新建报告（源自 ${rep.report_no || "示例数据"}，附件已保留可增删）`
            : `正在编辑：${rep.report_no}`;
    }
    showMessage(document.querySelector("#reportFormMessage"), "");
}

function collectReportFormPayload() {
    const form = document.querySelector("#reportBuilderForm");
    const checkedAppraisers = Array.from(
        document.querySelectorAll('#reportAppraiserCheckList input[name="appraiser_id"]:checked')
    ).map((el) => Number(el.value));

    return {
        template_type: form.elements.template_type.value,
        report_year: form.elements.report_year.value.trim(),
        report_seq: form.elements.report_seq.value.trim(),
        report_no: form.elements.report_no.value.trim(),
        client_name: form.elements.client_name.value.trim(),
        location_brief: form.elements.location_brief.value.trim(),
        project_name: form.elements.project_name.value.trim(),
        purpose: form.elements.purpose.value.trim(),
        survey_date: form.elements.survey_date.value,
        issue_date: form.elements.issue_date.value,
        rounding_mode: form.elements.rounding_mode.value,
        build_year: form.elements.build_year.value.trim(),
        property_attr: form.elements.property_attr.value,
        land_mode: form.elements.land_mode.value,
        land_usage: form.elements.land_usage.value,
        appraiser_ids: checkedAppraisers,
        items: collectReportItemsFromTable(),
        descriptions: {
            desc_location: form.elements.desc_location.value.trim(),
            desc_physical_basic: form.elements.desc_physical_basic.value.trim(),
            desc_physical_maint: form.elements.desc_physical_maint.value.trim(),
            desc_physical_facility: form.elements.desc_physical_facility.value.trim(),
            desc_rights: form.elements.desc_rights.value.trim(),
            desc_summary: form.elements.desc_summary.value.trim(),
        },
        attachments: state.reportAttachments,
    };
}

async function saveReportAndMaybeExport(shouldExport = false) {
    const form = document.querySelector("#reportBuilderForm");
    const msg = document.querySelector("#reportFormMessage");
    const reportId = form.elements.id.value.trim();
    const payload = collectReportFormPayload();

    showMessage(msg, shouldExport ? "正在保存记录并生成 Word 报告 (.docx)..." : "正在保存评估报告...");
    try {
        const url = reportId ? `/api/admin/reports/${reportId}` : "/api/admin/reports";
        const method = reportId ? "PUT" : "POST";
        const data = await request(url, {
            method,
            body: JSON.stringify(payload),
        });
        const saved = data.report;
        form.elements.id.value = String(saved.id);
        form.elements.report_seq.value = saved.report_seq;
        form.elements.report_no.value = saved.report_no;
        const titleEl = document.querySelector("#reportFormModeTitle");
        if (titleEl) titleEl.textContent = `正在编辑：${saved.report_no}`;
        updateReportHeaderPreviews();
        await loadReportList();

        if (shouldExport) {
            showMessage(msg, `报告 ${saved.report_no} 已保存，正在下载 Word 文档...`);
            window.location.href = `/api/admin/reports/${saved.id}/export.docx`;
        } else {
            showMessage(msg, `报告 ${saved.report_no} 已保存成功！点击“返回报告列表”可回到总览。`);
        }
    } catch (error) {
        showMessage(msg, error.message, true);
    }
}

document.querySelector("#newReportBtn")?.addEventListener("click", () => openNewReportEditor());
document.querySelector("#gotoReportPresetsBtn")?.addEventListener("click", () => switchView("report_presets"));
document.querySelector("#backToReportsBtn")?.addEventListener("click", () => switchView("reports"));
document.querySelector("#backToReportsBottomBtn")?.addEventListener("click", () => switchView("reports"));

document.querySelector("#resetReportFormBtn")?.addEventListener("click", () => {
    if (confirm("确定清空当前表单并重置为空白报告吗？")) {
        resetReportBuilderForm();
    }
});

document.querySelector("#fillSampleReportBtn")?.addEventListener("click", async () => {
    const sample = {
        template_type: "rent_comparison",
        report_year: state.reportCurrentYear || "2026",
        report_seq: state.reportNextSeq || "080",
        client_name: "枣庄港航贸易集团有限公司",
        location_brief: "枣庄市薛城区光明大道3666号国运花苑7号楼301室、8号楼301室及8号楼101室三处商业房地产",
        project_name: "枣庄市薛城区光明大道3666号国运花苑7号楼301商业房地产、8号楼301商业房地产及8号楼101商业房地产市场租金价格评估",
        purpose: "为委托方确定房地产出租租金价格提供参考依据。",
        survey_date: "2026-12-02",
        issue_date: "2026-12-07",
        rounding_mode: "ceil",
        build_year: "2013",
        property_attr: "小区配套商业",
        land_mode: "出让",
        land_usage: "商服用地",
        items: [
            {
                name: "国运花苑7号楼301室",
                cert_no: "鲁（2024）枣庄市不动产权第4007396号",
                structure: "钢混",
                usage: "商业",
                floors: "3/29",
                area: "710.00",
                unit_price: "0.25",
                annual_rent: "64788",
                interior_note: "室内为毛坯状态，水泥砂浆地面，未设置吊顶，无独立临街门面及专用电梯，人员通达主要依靠内部公共楼梯",
            },
            {
                name: "国运花苑8号楼301室",
                cert_no: "鲁（2024）枣庄市不动产权第4007398号",
                structure: "钢混",
                usage: "商业",
                floors: "3/29",
                area: "1310.52",
                unit_price: "0.25",
                annual_rent: "119585",
                interior_note: "同为毛坯空置状态，无独立临街门面及对外出入口，客流导入能力较弱",
            },
            {
                name: "国运花苑8号楼101室",
                cert_no: "暂未办理产权证书",
                structure: "钢混",
                usage: "商业",
                floors: "1-2/29",
                area: "424.99",
                unit_price: "0.48",
                annual_rent: "74459",
                interior_note: "室内为瓷砖地面，已实施简单装饰装修，周边场地平整空旷，停车条件相对便利",
            },
        ],
        descriptions: {},
        attachments: { site_photos: [], client_license: [], property_certs: [], purchase_contracts: [] },
    };
    try {
        const res = await request("/api/admin/reports/draft-descriptions", {
            method: "POST",
            body: JSON.stringify(sample),
        });
        sample.descriptions = res.descriptions || {};
    } catch (_) {}
    fillReportBuilderForm(sample, true);
    const titleEl = document.querySelector("#reportFormModeTitle");
    if (titleEl) titleEl.textContent = "新建评估报告（已填写示例数据）";
});

document.querySelector("#refreshReportsBtn")?.addEventListener("click", loadReportList);
document.querySelector("#reportHistorySearch")?.addEventListener("input", loadReportList);

document.querySelector("#reportYearInput")?.addEventListener("input", () => {
    state.reportNoCustom = false;
    updateReportHeaderPreviews();
});
document.querySelector("#reportSeqInput")?.addEventListener("input", () => {
    state.reportNoCustom = false;
    updateReportHeaderPreviews();
});
document.querySelector("#reportNoInput")?.addEventListener("input", () => {
    state.reportNoCustom = true;
    const badge = document.querySelector("#reportLiveNoBadge");
    if (badge) badge.textContent = document.querySelector("#reportNoInput").value.trim();
});
document.querySelector("#reportSurveyDateInput")?.addEventListener("change", updateReportHeaderPreviews);
document.querySelector("#reportIssueDateInput")?.addEventListener("change", updateReportHeaderPreviews);

document.querySelector("#autoFillProjectNameBtn")?.addEventListener("click", () => {
    const loc = document.querySelector("#reportLocationInput")?.value.trim() || "";
    if (!loc) {
        alert("请先填写上方的“估价对象坐落概括”。");
        return;
    }
    const target = document.querySelector("#reportProjectNameInput");
    if (target) target.value = loc.endsWith("评估") ? loc : `${loc}市场租金价格评估`;
});

document.querySelector("#addReportItemRowBtn")?.addEventListener("click", () => addReportItemRow({}));

document.querySelector("#recalcAllReportItemsBtn")?.addEventListener("click", () => {
    const mode = document.querySelector("#reportRoundingMode")?.value || "round";
    document.querySelectorAll("#reportItemsBody .report-item-card").forEach((card) => {
        card.dataset.manualRent = "0";
        const area = card.querySelector('[data-item-field="area"]').value;
        const price = card.querySelector('[data-item-field="unit_price"]').value;
        if (area || price) {
            card.querySelector('[data-item-field="annual_rent"]').value = String(calcRowAnnualRent(area, price, mode));
        }
    });
    updateReportItemTotals();
});

document.querySelector("#reportRoundingMode")?.addEventListener("change", (event) => {
    const mode = event.target.value || "round";
    document.querySelectorAll("#reportItemsBody .report-item-card").forEach((card) => {
        if (card.dataset.manualRent === "1") return;
        const area = card.querySelector('[data-item-field="area"]').value;
        const price = card.querySelector('[data-item-field="unit_price"]').value;
        if (area || price) {
            card.querySelector('[data-item-field="annual_rent"]').value = String(calcRowAnnualRent(area, price, mode));
        }
    });
    updateReportItemTotals();
});

document.querySelector("#reportItemsBody")?.addEventListener("input", (event) => {
    if (event.target.matches("textarea.auto-grow-cell")) {
        autoResizeItemTextarea(event.target);
    }
    const field = event.target.dataset.itemField;
    if (!field) return;
    const card = event.target.closest(".report-item-card");
    if (!card) return;
    const mode = document.querySelector("#reportRoundingMode")?.value || "round";
    if (field === "area" || field === "unit_price") {
        if (card.dataset.manualRent !== "1") {
            const area = card.querySelector('[data-item-field="area"]').value;
            const price = card.querySelector('[data-item-field="unit_price"]').value;
            card.querySelector('[data-item-field="annual_rent"]').value =
                (area && price) ? String(calcRowAnnualRent(area, price, mode)) : "";
        }
        updateReportItemTotals();
    } else if (field === "annual_rent") {
        card.dataset.manualRent = event.target.value.trim() !== "" ? "1" : "0";
        updateReportItemTotals();
    }
});

document.querySelector("#reportItemsBody")?.addEventListener("click", (event) => {
    if (event.target.dataset.fillNocert) {
        const card = event.target.closest(".report-item-card");
        if (card) {
            const certEl = card.querySelector('[data-item-field="cert_no"]');
            certEl.value = "暂未办理产权证书";
        }
        return;
    }
    if (event.target.dataset.removeReportItem) {
        const container = document.querySelector("#reportItemsBody");
        if (container.querySelectorAll(".report-item-card").length <= 1) {
            alert("至少需保留 1 处估价对象明细。");
            return;
        }
        event.target.closest(".report-item-card")?.remove();
        updateReportItemTotals();
    }
});

document.querySelector("#generateReportDescBtn")?.addEventListener("click", async () => {
    const form = document.querySelector("#reportBuilderForm");
    const msg = document.querySelector("#reportFormMessage");
    const hasExisting = ["desc_location", "desc_physical_basic", "desc_physical_maint", "desc_physical_facility", "desc_rights", "desc_summary"]
        .some((k) => form.elements[k].value.trim() !== "");
    if (hasExisting && !confirm("当前描述框中已有内容，确定按最新坐落和明细表重新生成初稿并覆盖吗？")) {
        return;
    }
    try {
        const payload = collectReportFormPayload();
        const data = await request("/api/admin/reports/draft-descriptions", {
            method: "POST",
            body: JSON.stringify(payload),
        });
        const desc = data.descriptions || {};
        Object.entries(desc).forEach(([k, val]) => {
            if (form.elements[k]) form.elements[k].value = val || "";
        });
        showMessage(msg, "已根据上方坐落与明细表生成现场查勘描述初稿，可直接在此微调。");
    } catch (error) {
        showMessage(msg, error.message, true);
    }
});

document.querySelectorAll("[data-att-input]").forEach((input) => {
    input.addEventListener("change", async (event) => {
        const group = event.target.dataset.attInput;
        const files = event.target.files;
        if (group && files && files.length) {
            await uploadReportAttachmentFiles(group, files);
        }
        event.target.value = "";
    });
});

document.querySelector("#reportEditorPanel")?.addEventListener("click", (event) => {
    const moveDir = event.target.dataset.attMove;
    const rmFlag = event.target.dataset.attRm;
    const group = event.target.dataset.attGrp;
    const idx = Number(event.target.dataset.attIdx);
    if (!group || !Number.isInteger(idx)) return;
    const arr = state.reportAttachments[group];
    if (!Array.isArray(arr)) return;
    if (rmFlag) {
        arr.splice(idx, 1);
        renderReportAttachmentGroup(group);
        return;
    }
    if (moveDir) {
        const nextIdx = idx + Number(moveDir);
        if (nextIdx >= 0 && nextIdx < arr.length) {
            const [item] = arr.splice(idx, 1);
            arr.splice(nextIdx, 0, item);
            renderReportAttachmentGroup(group);
        }
    }
});

document.querySelector("#reportBuilderForm")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    await saveReportAndMaybeExport(false);
});

document.querySelector("#saveAndExportReportBtn")?.addEventListener("click", async () => {
    const form = document.querySelector("#reportBuilderForm");
    if (form && !form.reportValidity()) return;
    await saveReportAndMaybeExport(true);
});

document.querySelector("#reportHistoryRows")?.addEventListener("click", async (event) => {
    const editId = event.target.dataset.editReport;
    const copyId = event.target.dataset.copyReport;
    const delId = event.target.dataset.deleteReport;
    const msg = document.querySelector("#reportListMessage");
    try {
        if (editId) {
            if (!state.reportPresetsLoaded) await loadReportPresets();
            const data = await request(`/api/admin/reports/${editId}`);
            fillReportBuilderForm(data.report, false);
            switchView("report_editor");
            return;
        }
        if (copyId) {
            if (!state.reportPresetsLoaded) await loadReportPresets();
            const data = await request(`/api/admin/reports/${copyId}`);
            fillReportBuilderForm(data.report, true);
            switchView("report_editor");
            return;
        }
        if (delId && confirm("确定删除这条评估报告记录吗？")) {
            await request(`/api/admin/reports/${delId}`, { method: "DELETE" });
            showMessage(msg, "评估报告记录已删除。");
            await loadReportList();
        }
    } catch (error) {
        showMessage(msg, error.message, true);
    }
});

// ==================== 机构双证 & 估价师弹窗维护 ====================
document.querySelector("#reportOrgPresetForm")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const msg = document.querySelector("#reportOrgPresetMsg");
    showMessage(msg, "正在保存机构信息与证照...");
    try {
        const fd = new FormData();
        ["org_name", "org_phone", "org_address", "org_credit_code", "org_legal_rep", "org_grade", "org_cert_no", "org_valid_from", "org_valid_to"].forEach((k) => {
            fd.append(k, form.elements[k].value.trim());
        });
        const licFile = form.elements.org_license_file.files[0];
        if (licFile) fd.append("org_license_file", await normalizeImageFile(licFile, 1800), licFile.name);
        const qualFile = form.elements.org_qual_file.files[0];
        if (qualFile) fd.append("org_qual_file", await normalizeImageFile(qualFile, 1800), qualFile.name);

        const resp = await fetch("/api/admin/report-presets", {
            method: "POST",
            body: fd,
            credentials: "same-origin",
        });
        const data = await resp.json();
        if (!resp.ok || data.ok === false) {
            throw new Error(data.message || "保存机构信息失败");
        }
        form.elements.org_license_file.value = "";
        form.elements.org_qual_file.value = "";
        await loadReportPresets();
        showMessage(msg, "机构信息及双证预置已更新。");
    } catch (error) {
        showMessage(msg, error.message, true);
    }
});

function openAddAppraiserModal() {
    const form = document.querySelector("#reportAppraiserForm");
    if (form) {
        form.reset();
        form.elements.id.value = "";
        form.elements.sort_order.value = "50";
    }
    const titleEl = document.querySelector("#reportAppraiserFormTitle");
    if (titleEl) titleEl.textContent = "新增注册估价师";
    showMessage(document.querySelector("#appraiserModalMsg"), "");
    openModal("appraiserModal");
}

document.querySelector("#openAddAppraiserModalBtn")?.addEventListener("click", openAddAppraiserModal);
document.querySelector("#quickAddAppraiserInEditorBtn")?.addEventListener("click", openAddAppraiserModal);

document.querySelector("#reportAppraiserForm")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const modalMsg = document.querySelector("#appraiserModalMsg");
    const listMsg = document.querySelector("#reportAppraiserMsg");
    const apId = form.elements.id.value.trim();
    showMessage(modalMsg, "正在保存估价师证照信息...");
    try {
        const fd = new FormData();
        fd.append("name", form.elements.name.value.trim());
        fd.append("reg_no", form.elements.reg_no.value.trim());
        fd.append("sort_order", form.elements.sort_order.value || "50");
        fd.append("status", "active");
        const certFile = form.elements.cert_file.files[0];
        if (certFile) fd.append("cert_file", await normalizeImageFile(certFile, 1800), certFile.name);

        const url = apId ? `/api/admin/report-appraisers/${apId}` : "/api/admin/report-appraisers";
        const resp = await fetch(url, {
            method: "POST",
            body: fd,
            credentials: "same-origin",
        });
        const data = await resp.json();
        if (!resp.ok || data.ok === false) {
            throw new Error(data.message || "保存估价师失败");
        }
        closeModal("appraiserModal");
        await loadReportPresets();
        showMessage(listMsg, "注册估价师证照库已更新。");
    } catch (error) {
        showMessage(modalMsg, error.message, true);
    }
});

document.querySelector("#reportAppraiserRows")?.addEventListener("click", async (event) => {
    const editId = event.target.dataset.editAppraiser;
    const delId = event.target.dataset.deleteAppraiser;
    const msg = document.querySelector("#reportAppraiserMsg");
    if (editId) {
        const ap = (state.reportPresets.appraisers || []).find((x) => String(x.id) === String(editId));
        const form = document.querySelector("#reportAppraiserForm");
        if (ap && form) {
            form.elements.id.value = String(ap.id);
            form.elements.name.value = ap.name || "";
            form.elements.reg_no.value = ap.reg_no || "";
            form.elements.sort_order.value = String(ap.sort_order ?? 50);
            form.elements.cert_file.value = "";
            const titleEl = document.querySelector("#reportAppraiserFormTitle");
            if (titleEl) titleEl.textContent = `编辑估价师：${ap.name}（不换证书可留空）`;
            showMessage(document.querySelector("#appraiserModalMsg"), "");
            openModal("appraiserModal");
        }
        return;
    }
    if (delId && confirm("确定从预置证照库中删除这位估价师吗？")) {
        try {
            await request(`/api/admin/report-appraisers/${delId}`, { method: "DELETE" });
            await loadReportPresets();
            showMessage(msg, "已删除该估价师记录。");
        } catch (error) {
            showMessage(msg, error.message, true);
        }
    }
});

updateTagFilterVisibility();
checkLogin().catch(() => {
    adminView.classList.add("hidden");
    loginView.classList.remove("hidden");
});

const BASE_URL = "https://zhongxinpm.cn";
const TOKEN_KEY = "zx_cms_token";
const USER_KEY = "zx_cms_user";

function getToken() {
  try {
    return wx.getStorageSync(TOKEN_KEY) || "";
  } catch (_) {
    return "";
  }
}

function setToken(token) {
  try {
    if (token) {
      wx.setStorageSync(TOKEN_KEY, token);
    } else {
      wx.removeStorageSync(TOKEN_KEY);
    }
  } catch (_) {}
}

function getCachedUser() {
  try {
    return wx.getStorageSync(USER_KEY) || null;
  } catch (_) {
    return null;
  }
}

function setCachedUser(user) {
  try {
    if (user) {
      wx.setStorageSync(USER_KEY, user);
    } else {
      wx.removeStorageSync(USER_KEY);
    }
  } catch (_) {}
}

function clearAuth() {
  setToken("");
  setCachedUser(null);
  const app = getApp();
  if (app && app.globalData) {
    app.globalData.user = null;
  }
}

function authHeaders(extra = {}) {
  const headers = {
    "X-Client-Type": "miniprogram",
    ...extra,
  };
  const token = getToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  return headers;
}

function toAbsUrl(path) {
  const raw = String(path || "").trim();
  if (!raw) return "";
  if (/^https?:\/\//i.test(raw)) return raw;
  return `${BASE_URL}/${raw.replace(/^\/+/, "")}`;
}

function request({ url, method = "GET", data, headers = {} }) {
  return new Promise((resolve, reject) => {
    wx.request({
      url: url.startsWith("http") ? url : `${BASE_URL}${url}`,
      method,
      data,
      header: authHeaders({
        "Content-Type": "application/json",
        ...headers,
      }),
      success(res) {
        const body = res.data && typeof res.data === "object"
          ? res.data
          : { ok: false, message: `服务器响应异常 (${res.statusCode})` };
        if (res.statusCode === 401) {
          clearAuth();
        }
        if (res.statusCode >= 200 && res.statusCode < 300 && body.ok !== false) {
          resolve(body);
        } else {
          const err = new Error(body.message || `请求失败 (${res.statusCode})`);
          err.statusCode = res.statusCode;
          reject(err);
        }
      },
      fail() {
        reject(new Error("网络连接失败，请检查网络或确认服务器域名配置"));
      },
    });
  });
}

function uploadFile({ url, filePath, name, formData = {} }) {
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url: url.startsWith("http") ? url : `${BASE_URL}${url}`,
      filePath,
      name,
      formData,
      header: authHeaders(),
      success(res) {
        let body = {};
        try {
          body = JSON.parse(res.data || "{}");
        } catch (_) {
          body = { ok: false, message: `上传响应异常 (${res.statusCode})` };
        }
        if (res.statusCode === 401) {
          clearAuth();
        }
        if (res.statusCode >= 200 && res.statusCode < 300 && body.ok !== false) {
          resolve(body);
        } else {
          reject(new Error(body.message || `上传失败 (${res.statusCode})`));
        }
      },
      fail() {
        reject(new Error("文件上传失败，请检查网络连接"));
      },
    });
  });
}

function formatBytes(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

function getFileExt(filename) {
  const parts = String(filename || "").toLowerCase().split(".");
  return parts.length > 1 ? parts.pop() : "";
}

function userRoleLabel(user) {
  if (!user) return "";
  if (user.is_manager || user.user_category === "manager") return "管理人员";
  if (user.is_admin || user.user_category === "internal") return "内部人员";
  return "投标/拍卖客户";
}

function downloadAndOpenFile(urlPath, originalName) {
  const ext = getFileExt(originalName);
  const openableTypes = ["doc", "docx", "xls", "xlsx", "ppt", "pptx", "pdf"];
  const imageTypes = ["jpg", "jpeg", "png", "webp"];
  const fullUrl = urlPath.startsWith("http") ? urlPath : `${BASE_URL}${urlPath}`;

  wx.showLoading({ title: "正在下载文件...", mask: true });
  return new Promise((resolve, reject) => {
    const safeName = String(originalName || `file_${Date.now()}.${ext || "bin"}`)
      .replace(/[\\/:*?"<>|\s]+/g, "_")
      .slice(-60);
    const targetPath = `${wx.env.USER_DATA_PATH}/${Date.now()}_${safeName}`;

    wx.downloadFile({
      url: fullUrl,
      filePath: targetPath,
      header: authHeaders(),
      success(res) {
        wx.hideLoading();
        if (res.statusCode !== 200) {
          wx.showToast({ title: "暂无下载权限或文件异常", icon: "none" });
          reject(new Error(`HTTP ${res.statusCode}`));
          return;
        }
        const localPath = res.filePath || res.tempFilePath;
        if (imageTypes.includes(ext)) {
          wx.previewImage({ urls: [localPath] });
          resolve(localPath);
          return;
        }
        if (openableTypes.includes(ext)) {
          wx.openDocument({
            filePath: localPath,
            fileType: ext,
            showMenu: true,
            success: () => resolve(localPath),
            fail: () => {
              wx.showToast({ title: "打开文档失败，请重试", icon: "none" });
              reject(new Error("openDocument failed"));
            },
          });
          return;
        }
        wx.showModal({
          title: "文件已下载",
          content: `压缩包（.${ext || "file"}）暂不支持在微信内直接预览，建议点击右上角转发或使用电脑浏览器登录 zhongxinpm.cn 下载。`,
          showCancel: false,
        });
        resolve(localPath);
      },
      fail() {
        wx.hideLoading();
        wx.showToast({ title: "下载失败，请检查网络", icon: "none" });
        reject(new Error("downloadFile failed"));
      },
    });
  });
}

function normalizeRichHtml(rawHtml) {
  let html = String(rawHtml || "").trim();
  if (!html) return "";
  if (!/<\/?[a-z][\s\S]*>/i.test(html)) {
    html = html
      .split(/\n+/)
      .filter((p) => p.trim())
      .map((p) => `<p style="margin:0 0 12px;line-height:1.8;">${p}</p>`)
      .join("");
  }
  // Convert relative src paths to absolute HTTPS URLs
  html = html.replace(/src=["'](?!https?:\/\/|data:)([^"']+)["']/gi, (_, rel) => {
    const clean = rel.replace(/^\/+/, "");
    return `src="${BASE_URL}/${clean}"`;
  });
  // Ensure images fit mobile width cleanly without blowing up sized QR/icon images
  html = html.replace(/<img\b([^>]*)>/gi, (_, attrs) => {
    const styleMatch = /\sstyle=(["'])([^"']*)\1/i.exec(attrs);
    if (styleMatch && /\bwidth\s*:\s*\d+px/i.test(styleMatch[2])) {
      const merged = `${styleMatch[2]};max-width:100%;height:auto;`;
      const updated = attrs.replace(styleMatch[0], ` style="${merged}"`);
      return `<img${updated} />`;
    }
    const cleaned = attrs
      .replace(/\s(width|height)=["'][^"']*["']/gi, "")
      .replace(/\sstyle=["'][^"']*["']/gi, "");
    return `<img${cleaned} style="max-width:100%;height:auto;display:block;margin:12px auto;border-radius:6px;" />`;
  });
  // Ensure tables don't overflow
  html = html.replace(/<table\b([^>]*)>/gi, '<table$1 style="width:100%;border-collapse:collapse;font-size:13px;">');
  return html;
}

module.exports = {
  BASE_URL,
  getToken,
  setToken,
  getCachedUser,
  setCachedUser,
  clearAuth,
  authHeaders,
  toAbsUrl,
  request,
  uploadFile,
  formatBytes,
  getFileExt,
  userRoleLabel,
  downloadAndOpenFile,
  normalizeRichHtml,
};

const api = require("../../utils/api");

const PAY_STATUS_MAP = {
  pending: "待核销审核",
  paid: "已确认·已开通",
  rejected: "审核未通过",
};

const SUB_STATUS_MAP = {
  submitted: "已提交·待审阅",
  approved: "审核合格",
  rejected: "需补充修改",
};

Page({
  data: {
    user: null,
    displayName: "",
    roleLabel: "",
    isAdmin: false,
    activeTab: "materials",
    adminMaterials: [],
    unlockedGroups: [],
    payments: [],
    submissions: [],
    showPwdPanel: false,
    oldPwd: "",
    newPwd: "",
    confirmPwd: "",
    savingPwd: false,
  },

  onShow() {
    this.refreshAll();
  },

  onPullDownRefresh() {
    this.refreshAll().finally(() => wx.stopPullDownRefresh());
  },

  async refreshAll() {
    const app = getApp();
    const user = await app.syncSession();
    if (!user) {
      this.setData({
        user: null,
        isAdmin: false,
        adminMaterials: [],
        unlockedGroups: [],
        payments: [],
        submissions: [],
      });
      return;
    }
    this.setData({
      user,
      displayName: user.is_manager ? user.username : (user.display_name || user.username),
      roleLabel: api.userRoleLabel(user),
      isAdmin: Boolean(user.is_admin),
    });
    await Promise.all([
      this.loadMaterials(),
      this.loadPayments(),
      this.loadSubmissions(),
    ]);
  },

  async loadMaterials() {
    try {
      const res = await api.request({ url: "/api/materials" });
      const adminMats = (res.materials || []).map((m) => ({
        ...m,
        sizeText: api.formatBytes(m.file_size),
      }));
      const groups = (res.unlocked_articles || []).map((g) => ({
        ...g,
        materials: (g.materials || []).map((m) => ({
          ...m,
          sizeText: api.formatBytes(m.file_size),
        })),
      }));
      this.setData({
        isAdmin: Boolean(res.is_admin),
        adminMaterials: adminMats,
        unlockedGroups: groups,
      });
    } catch (_) {}
  },

  async loadPayments() {
    try {
      const res = await api.request({ url: "/api/payments" });
      const list = (res.payments || []).map((p) => ({
        ...p,
        statusLabel: PAY_STATUS_MAP[p.status] || p.status,
        dateText: String(p.created_at || "").slice(0, 10),
      }));
      this.setData({ payments: list });
    } catch (_) {}
  },

  async loadSubmissions() {
    try {
      const res = await api.request({ url: "/api/submissions" });
      const list = (res.submissions || []).map((s) => ({
        ...s,
        statusLabel: SUB_STATUS_MAP[s.status] || s.status,
        sizeText: api.formatBytes(s.file_size),
        dateText: String(s.created_at || "").slice(0, 10),
      }));
      this.setData({ submissions: list });
    } catch (_) {}
  },

  switchPortalTab(e) {
    this.setData({ activeTab: e.currentTarget.dataset.tab || "materials" });
  },

  goLogin() {
    wx.navigateTo({ url: "/pages/login/login?tab=login" });
  },

  goRegister() {
    wx.navigateTo({ url: "/pages/login/login?tab=register" });
  },

  goAuction() {
    wx.switchTab({ url: "/pages/auction/auction" });
  },

  goContact() {
    wx.navigateTo({ url: "/pages/contact/contact" });
  },

  goQuickPublish() {
    wx.navigateTo({ url: "/pages/publish/publish" });
  },

  openArticle(e) {
    const id = e.currentTarget.dataset.id;
    if (id) {
      wx.navigateTo({ url: `/pages/article/article?id=${id}` });
    }
  },

  downloadAdminMaterial(e) {
    const id = e.currentTarget.dataset.id;
    const name = e.currentTarget.dataset.name || "material.pdf";
    api.downloadAndOpenFile(`/api/materials/${id}/download`, name).catch(() => {});
  },

  downloadMemberMaterial(e) {
    const id = e.currentTarget.dataset.id;
    const aid = e.currentTarget.dataset.articleId;
    const name = e.currentTarget.dataset.name || "material.pdf";
    api.downloadAndOpenFile(`/api/materials/${id}/download?article_id=${aid}`, name).catch(() => {});
  },

  openReceipt(e) {
    const id = e.currentTarget.dataset.id;
    const name = e.currentTarget.dataset.name || "receipt.jpg";
    api.downloadAndOpenFile(`/api/payments/${id}/receipt`, name).catch(() => {});
  },

  openSubmission(e) {
    const id = e.currentTarget.dataset.id;
    const name = e.currentTarget.dataset.name || "submission.pdf";
    api.downloadAndOpenFile(`/api/submissions/${id}/download`, name).catch(() => {});
  },

  deleteSubmission(e) {
    const id = e.currentTarget.dataset.id;
    wx.showModal({
      title: "撤回材料",
      content: "确定撤回并删除这份已提交的报名材料吗？",
      success: async (res) => {
        if (!res.confirm) return;
        try {
          await api.request({ url: `/api/submissions/${id}`, method: "DELETE" });
          wx.showToast({ title: "已撤回", icon: "success" });
          await this.loadSubmissions();
        } catch (err) {
          wx.showToast({ title: err.message || "撤回失败", icon: "none" });
        }
      },
    });
  },

  togglePwdPanel() {
    this.setData({
      showPwdPanel: !this.data.showPwdPanel,
      oldPwd: "",
      newPwd: "",
      confirmPwd: "",
    });
  },

  onPwdInput(e) {
    const field = e.currentTarget.dataset.field;
    if (field) this.setData({ [field]: e.detail.value });
  },

  async savePassword() {
    const { oldPwd, newPwd, confirmPwd } = this.data;
    if (!oldPwd || !newPwd) {
      wx.showToast({ title: "请填写当前密码和新密码", icon: "none" });
      return;
    }
    if (newPwd !== confirmPwd) {
      wx.showToast({ title: "两次输入的新密码不一致", icon: "none" });
      return;
    }
    if (newPwd.length < 8 || !/[A-Za-z]/.test(newPwd) || !/\d/.test(newPwd)) {
      wx.showToast({ title: "新密码至少 8 位且含字母数字", icon: "none" });
      return;
    }
    this.setData({ savingPwd: true });
    try {
      await api.request({
        url: "/api/auth/password",
        method: "POST",
        data: { old_password: oldPwd, new_password: newPwd },
      });
      wx.showToast({ title: "密码已更新", icon: "success" });
      this.togglePwdPanel();
    } catch (err) {
      wx.showToast({ title: err.message || "修改失败", icon: "none" });
    } finally {
      this.setData({ savingPwd: false });
    }
  },

  handleLogout() {
    wx.showModal({
      title: "退出登录",
      content: "确定退出当前账号吗？",
      success: async (res) => {
        if (!res.confirm) return;
        await api.request({ url: "/api/auth/logout", method: "POST", data: {} }).catch(() => {});
        api.clearAuth();
        this.setData({ user: null, showPwdPanel: false });
        wx.showToast({ title: "已退出登录", icon: "none" });
      },
    });
  },

  callPhone() {
    wx.makePhoneCall({ phoneNumber: "15963107578" });
  },

  copyWebUrl() {
    wx.setClipboardData({
      data: "https://zhongxinpm.cn",
      success: () => wx.showToast({ title: "官网地址已复制", icon: "success" }),
    });
  },

  openLegal(e) {
    const type = e.currentTarget.dataset.type || "privacy";
    wx.navigateTo({ url: `/pages/legal/legal?type=${type}` });
  },

  onShareAppMessage() {
    return {
      title: "众信评估",
      path: "/pages/index/index",
      imageUrl: "/images/share-cover.jpg",
    };
  },
});

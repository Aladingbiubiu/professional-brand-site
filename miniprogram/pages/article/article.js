const api = require("../../utils/api");

const CATEGORY_MAP = {
  auction: "拍卖公告",
  investment: "招商信息",
  industry: "行业动态",
  case: "项目案例",
  law: "法律法规",
  wechat: "公众号资讯",
};

const SUB_STATUS_MAP = {
  submitted: "已提交·待审阅",
  approved: "审核合格",
  rejected: "需补充修改",
};

Page({
  data: {
    articleId: "",
    loading: true,
    article: null,
    categoryLabel: "",
    coverUrl: "",
    bodyHtml: "",
    showMaterialsCard: false,
    matInfo: {},
    paymentQrUrl: "",
    materials: [],
    mySubmissions: [],
    receiptFilePath: "",
    receiptFileName: "",
    payerNote: "",
    submittingPay: false,
    subFilePath: "",
    subFileName: "",
    subNote: "",
    submittingSub: false,
  },

  onLoad(options) {
    const id = options && options.id ? String(options.id) : "";
    this.setData({ articleId: id });
    if (id) {
      this.loadAll();
    } else {
      this.setData({ loading: false });
    }
  },

  onShow() {
    // Reload materials/access status after returning from login page
    if (this.data.articleId && this.data.article) {
      this.loadMaterials();
    }
  },

  onPullDownRefresh() {
    this.loadAll().finally(() => wx.stopPullDownRefresh());
  },

  async loadAll() {
    this.setData({ loading: true });
    try {
      const res = await api.request({ url: `/api/articles/${this.data.articleId}` });
      const article = res.article;
      this.setData({
        article,
        categoryLabel: CATEGORY_MAP[article.category] || article.category,
        coverUrl: article.cover_image ? api.toAbsUrl(article.cover_image) : "",
        bodyHtml: api.normalizeRichHtml(article.body),
      });
      wx.setNavigationBarTitle({ title: CATEGORY_MAP[article.category] || "公告详情" });
      await this.loadMaterials();
    } catch (err) {
      wx.showToast({ title: err.message || "加载失败", icon: "none" });
    } finally {
      this.setData({ loading: false });
    }
  },

  async loadMaterials() {
    const article = this.data.article;
    if (!article) return;
    try {
      const res = await api.request({ url: `/api/materials?article_id=${this.data.articleId}` });
      const materials = (res.materials || []).map((m) => ({
        ...m,
        sizeText: api.formatBytes(m.file_size),
      }));
      const count = Number(res.count || materials.length || 0);
      const showCard = count > 0 || article.category === "auction";
      this.setData({
        showMaterialsCard: showCard,
        matInfo: res,
        paymentQrUrl: res.payment_qr_image ? api.toAbsUrl(res.payment_qr_image) : "",
        materials,
      });
      if (!res.requires_login && res.has_access) {
        this.loadMySubmissions();
      }
    } catch (_) {}
  },

  async loadMySubmissions() {
    try {
      const res = await api.request({ url: `/api/submissions?article_id=${this.data.articleId}` });
      const list = (res.submissions || []).map((item) => ({
        ...item,
        statusLabel: SUB_STATUS_MAP[item.status] || item.status,
      }));
      this.setData({ mySubmissions: list });
    } catch (_) {}
  },

  previewCover() {
    if (this.data.coverUrl) {
      wx.previewImage({ urls: [this.data.coverUrl] });
    }
  },

  previewQr() {
    if (this.data.paymentQrUrl) {
      wx.previewImage({ urls: [this.data.paymentQrUrl] });
    }
  },

  copyExternalUrl() {
    if (!this.data.article || !this.data.article.external_url) return;
    wx.setClipboardData({
      data: this.data.article.external_url,
      success: () => wx.showToast({ title: "链接已复制", icon: "success" }),
    });
  },

  goLogin() {
    wx.navigateTo({ url: "/pages/login/login?returnBack=1" });
  },

  onPayerNoteInput(e) {
    this.setData({ payerNote: e.detail.value || "" });
  },

  chooseReceiptImage() {
    wx.chooseMedia({
      count: 1,
      mediaType: ["image"],
      sourceType: ["album", "camera"],
      success: (res) => {
        const file = res.tempFiles && res.tempFiles[0];
        if (!file) return;
        const name = (file.tempFilePath || "").split("/").pop() || "receipt.jpg";
        this.setData({
          receiptFilePath: file.tempFilePath,
          receiptFileName: name,
        });
      },
    });
  },

  async submitPaymentReceipt() {
    if (!this.data.receiptFilePath) {
      wx.showToast({ title: "请先选择付款截图或回单照片", icon: "none" });
      return;
    }
    this.setData({ submittingPay: true });
    try {
      const res = await api.uploadFile({
        url: "/api/payments",
        filePath: this.data.receiptFilePath,
        name: "receipt",
        formData: {
          article_id: this.data.articleId,
          payer_note: this.data.payerNote.trim(),
        },
      });
      wx.showToast({ title: res.message || "付款凭证已提交", icon: "success" });
      this.setData({ receiptFilePath: "", receiptFileName: "", payerNote: "" });
      await this.loadMaterials();
    } catch (err) {
      wx.showToast({ title: err.message || "提交失败", icon: "none" });
    } finally {
      this.setData({ submittingPay: false });
    }
  },

  downloadMaterial(e) {
    const id = e.currentTarget.dataset.id;
    const name = e.currentTarget.dataset.name || "material.pdf";
    api.downloadAndOpenFile(`/api/materials/${id}/download?article_id=${this.data.articleId}`, name).catch(() => {});
  },

  chooseSubmissionFromChat() {
    wx.chooseMessageFile({
      count: 1,
      type: "file",
      extension: ["pdf", "doc", "docx", "xls", "xlsx", "jpg", "jpeg", "png", "zip", "rar"],
      success: (res) => {
        const file = res.tempFiles && res.tempFiles[0];
        if (!file) return;
        this.setData({
          subFilePath: file.path,
          subFileName: file.name || "报名材料",
        });
      },
    });
  },

  chooseSubmissionImage() {
    wx.chooseMedia({
      count: 1,
      mediaType: ["image"],
      sourceType: ["album", "camera"],
      success: (res) => {
        const file = res.tempFiles && res.tempFiles[0];
        if (!file) return;
        const name = (file.tempFilePath || "").split("/").pop() || "报名材料.jpg";
        this.setData({
          subFilePath: file.tempFilePath,
          subFileName: name,
        });
      },
    });
  },

  onSubNoteInput(e) {
    this.setData({ subNote: e.detail.value || "" });
  },

  async submitRegistrationFile() {
    if (!this.data.subFilePath) {
      wx.showToast({ title: "请先选择要上传的盖章报名文件", icon: "none" });
      return;
    }
    this.setData({ submittingSub: true });
    try {
      const res = await api.uploadFile({
        url: "/api/submissions",
        filePath: this.data.subFilePath,
        name: "files",
        formData: {
          article_id: this.data.articleId,
          project_name: (this.data.article && this.data.article.title) || "",
          note: this.data.subNote.trim(),
        },
      });
      wx.showToast({ title: res.message || "报名材料已上传", icon: "success" });
      this.setData({ subFilePath: "", subFileName: "", subNote: "" });
      await this.loadMySubmissions();
    } catch (err) {
      wx.showToast({ title: err.message || "上传失败", icon: "none" });
    } finally {
      this.setData({ submittingSub: false });
    }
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
          await this.loadMySubmissions();
        } catch (err) {
          wx.showToast({ title: err.message || "操作失败", icon: "none" });
        }
      },
    });
  },

  onShareAppMessage() {
    return {
      title: (this.data.article && this.data.article.title) || "众信评估",
      path: `/pages/article/article?id=${this.data.articleId}`,
      imageUrl: this.data.coverUrl || "/images/share-cover.jpg",
    };
  },

  onShareTimeline() {
    return {
      title: (this.data.article && this.data.article.title) || "众信评估",
      query: `id=${this.data.articleId}`,
      imageUrl: this.data.coverUrl || "/images/share-cover.jpg",
    };
  },
});

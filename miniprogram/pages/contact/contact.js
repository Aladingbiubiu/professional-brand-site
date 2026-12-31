const api = require("../../utils/api");

const TOPICS = [
  "价格评估",
  "拍卖服务",
  "房地产土地评估测绘",
  "资产评估与司法辅助",
  "其他业务咨询",
];

Page({
  data: {
    topics: TOPICS,
    topicIndex: 0,
    name: "",
    phone: "",
    company: "",
    message: "",
    agreed: false,
    submitting: false,
  },

  onLoad(options) {
    if (options && options.topic) {
      const target = decodeURIComponent(options.topic);
      const idx = TOPICS.indexOf(target);
      if (idx >= 0) {
        this.setData({ topicIndex: idx });
      }
    }
    const cached = api.getCachedUser();
    if (cached) {
      this.setData({
        name: cached.display_name || "",
        phone: cached.phone || "",
        company: cached.company || "",
      });
    }
  },

  onInput(e) {
    const field = e.currentTarget.dataset.field;
    if (field) this.setData({ [field]: e.detail.value });
  },

  onTopicChange(e) {
    this.setData({ topicIndex: Number(e.detail.value) || 0 });
  },

  toggleAgree() {
    this.setData({ agreed: !this.data.agreed });
  },

  openLegal(e) {
    const type = e.currentTarget.dataset.type || "privacy";
    wx.navigateTo({ url: `/pages/legal/legal?type=${type}` });
  },

  async submitInquiry() {
    const { name, phone, company, message, topics, topicIndex, agreed } = this.data;
    if (!agreed) {
      wx.showModal({
        title: "请先同意协议",
        content: "提交业务咨询涉及收集您的姓名和联系电话，请先阅读并勾选同意《用户服务协议》和《隐私政策》。",
        showCancel: false,
      });
      return;
    }
    if (!name.trim() || !phone.trim() || !company.trim() || !message.trim()) {
      wx.showToast({ title: "请完整填写需求信息", icon: "none" });
      return;
    }
    this.setData({ submitting: true });
    try {
      const res = await api.request({
        url: "/api/inquiries",
        method: "POST",
        data: {
          name: name.trim(),
          phone: phone.trim(),
          company: company.trim(),
          topic: topics[topicIndex],
          message: message.trim(),
        },
      });
      this.setData({ message: "" });
      wx.showModal({
        title: "提交成功",
        content: res.message || "我们已收到您的业务需求，工作人员将尽快与您联系。",
        showCancel: false,
      });
    } catch (err) {
      wx.showToast({ title: err.message || "提交失败", icon: "none" });
    } finally {
      this.setData({ submitting: false });
    }
  },

  callPhone() {
    wx.makePhoneCall({ phoneNumber: "15963107578" });
  },

  copyText(e) {
    const text = e.currentTarget.dataset.text;
    if (!text) return;
    wx.setClipboardData({
      data: text,
      success: () => wx.showToast({ title: "已复制到剪贴板", icon: "success" }),
    });
  },

  onShareAppMessage() {
    return {
      title: "众信评估",
      path: "/pages/index/index",
      imageUrl: "/images/share-cover.jpg",
    };
  },
});

const api = require("../../utils/api");

Page({
  data: {
    loading: true,
    auctions: [],
    investments: [],
    cases: [],
  },

  onLoad() {
    this.loadHomeData();
  },

  onPullDownRefresh() {
    this.loadHomeData().finally(() => wx.stopPullDownRefresh());
  },

  async loadHomeData() {
    this.setData({ loading: true });
    try {
      const [aRes, iRes, cRes] = await Promise.all([
        api.request({ url: "/api/articles?status=published&category=auction&limit=5" }),
        api.request({ url: "/api/articles?status=published&category=investment&limit=4" }),
        api.request({ url: "/api/articles?status=published&category=case&limit=3" }),
      ]);
      this.setData({
        auctions: aRes.articles || [],
        investments: iRes.articles || [],
        cases: cRes.articles || [],
      });
    } catch (err) {
      wx.showToast({ title: err.message || "加载失败", icon: "none" });
    } finally {
      this.setData({ loading: false });
    }
  },

  openArticle(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    wx.navigateTo({ url: `/pages/article/article?id=${id}` });
  },

  goAuction() {
    wx.switchTab({ url: "/pages/auction/auction" });
  },

  goInvestment() {
    wx.switchTab({ url: "/pages/investment/investment" });
  },

  goContact(e) {
    const topic = e.currentTarget.dataset.topic || "";
    const qs = topic ? `?topic=${encodeURIComponent(topic)}` : "";
    wx.navigateTo({ url: `/pages/contact/contact${qs}` });
  },

  callPhone() {
    wx.makePhoneCall({ phoneNumber: "15963107578" });
  },

  onShareAppMessage() {
    return {
      title: "众信评估",
      path: "/pages/index/index",
      imageUrl: "/images/share-cover.jpg",
    };
  },

  onShareTimeline() {
    return {
      title: "众信评估",
      imageUrl: "/images/share-cover.jpg",
    };
  },
});

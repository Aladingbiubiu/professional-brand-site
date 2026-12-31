const api = require("../../utils/api");

Page({
  data: {
    loading: true,
    loadingMore: false,
    activeTag: "",
    tags: [
      { label: "全部", value: "" },
      { label: "房地产", value: "房地产" },
      { label: "车辆", value: "车辆" },
      { label: "物资设备", value: "物资设备" },
      { label: "产权", value: "产权" },
      { label: "租赁权", value: "租赁权" },
      { label: "其他", value: "其他" },
    ],
    list: [],
    page: 1,
    totalPages: 1,
    total: 0,
  },

  onLoad() {
    this.fetchPage(1, false);
  },

  onPullDownRefresh() {
    this.fetchPage(1, false).finally(() => wx.stopPullDownRefresh());
  },

  onReachBottom() {
    this.loadMore();
  },

  selectTag(e) {
    const tag = e.currentTarget.dataset.tag || "";
    if (tag === this.data.activeTag) return;
    this.setData({ activeTag: tag, list: [], page: 1 });
    this.fetchPage(1, false);
  },

  async fetchPage(pageNum, append) {
    this.setData(append ? { loadingMore: true } : { loading: true });
    try {
      const tagQs = this.data.activeTag ? `&tag=${encodeURIComponent(this.data.activeTag)}` : "";
      const res = await api.request({
        url: `/api/articles?status=published&category=investment&page=${pageNum}&page_size=15${tagQs}`,
      });
      const items = (res.articles || []).map((item) => ({
        ...item,
        coverUrl: item.cover_image ? api.toAbsUrl(item.cover_image) : "",
      }));
      this.setData({
        list: append ? this.data.list.concat(items) : items,
        page: res.page || pageNum,
        totalPages: res.total_pages || 1,
        total: res.total || items.length,
      });
    } catch (err) {
      wx.showToast({ title: err.message || "加载失败", icon: "none" });
    } finally {
      this.setData({ loading: false, loadingMore: false });
    }
  },

  loadMore() {
    if (this.data.loadingMore || this.data.page >= this.data.totalPages) return;
    this.fetchPage(this.data.page + 1, true);
  },

  openArticle(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    wx.navigateTo({ url: `/pages/article/article?id=${id}` });
  },

  onShareAppMessage() {
    return {
      title: "众信评估 · 招商信息",
      path: "/pages/investment/investment",
      imageUrl: "/images/share-cover.jpg",
    };
  },

  onShareTimeline() {
    return {
      title: "众信评估 · 招商信息",
      imageUrl: "/images/share-cover.jpg",
    };
  },
});

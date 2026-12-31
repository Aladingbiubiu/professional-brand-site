const api = require("../../utils/api");

Page({
  data: {
    loading: true,
    loadingMore: false,
    keyword: "",
    list: [],
    filteredList: [],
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

  async fetchPage(pageNum, append) {
    this.setData(append ? { loadingMore: true } : { loading: true });
    try {
      const res = await api.request({
        url: `/api/articles?status=published&category=auction&page=${pageNum}&page_size=15`,
      });
      const nextList = append ? this.data.list.concat(res.articles || []) : (res.articles || []);
      this.setData({
        list: nextList,
        page: res.page || pageNum,
        totalPages: res.total_pages || 1,
        total: res.total || nextList.length,
      });
      this.applyFilter();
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

  onSearchInput(e) {
    this.setData({ keyword: e.detail.value || "" });
    this.applyFilter();
  },

  clearSearch() {
    this.setData({ keyword: "" });
    this.applyFilter();
  },

  applyFilter() {
    const kw = (this.data.keyword || "").trim().toLowerCase();
    const filtered = kw
      ? this.data.list.filter((item) =>
          `${item.title || ""} ${item.summary || ""} ${item.tag || ""}`.toLowerCase().includes(kw)
        )
      : this.data.list;
    this.setData({ filteredList: filtered });
  },

  openArticle(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    wx.navigateTo({ url: `/pages/article/article?id=${id}` });
  },

  onShareAppMessage() {
    return {
      title: "众信评估 · 拍卖公告",
      path: "/pages/auction/auction",
      imageUrl: "/images/share-cover.jpg",
    };
  },

  onShareTimeline() {
    return {
      title: "众信评估 · 拍卖公告",
      imageUrl: "/images/share-cover.jpg",
    };
  },
});

const api = require("../../utils/api");

const CATEGORY_VALUES = ["auction", "investment", "industry", "case", "law"];
const CATEGORY_LABELS = ["拍卖公告", "招商信息", "行业动态", "项目案例", "法律法规"];
const INVEST_TAGS = ["房地产", "车辆", "物资设备", "产权", "租赁权", "其他"];

Page({
  data: {
    templates: [
      { id: "auction_blue", shortName: "蓝白拍卖公告", shortDesc: "标准公告文号与分块", accent: "#0b3b8c" },
      { id: "property_gold", shortName: "暖金实景推介", shortDesc: "房产车辆大图推介", accent: "#c68b2c" },
      { id: "promo_red", shortName: "红金招商推文", shortDesc: "招商合作与品牌宣传", accent: "#b81d24" },
    ],
    templateId: "auction_blue",
    title: "",
    categoryValues: CATEGORY_VALUES,
    categoryLabels: CATEGORY_LABELS,
    categoryIndex: 0,
    investTags: INVEST_TAGS,
    tagIndex: 0,
    customTag: "",
    accessLabels: ["需缴费开通下载", "登录后免费下载"],
    accessValues: ["paid", "free"],
    accessIndex: 0,
    docNo: "",
    priceInfo: "",
    bodyText: "",
    images: [],
    coverIndex: 0,
    uploadingImg: false,
    includeFooter: true,
    syncWechat: true,
    oaConfigured: false,
    oaAppId: "wx49151001a12b381a",
    submitting: false,
  },

  onLoad() {
    const user = api.getCachedUser();
    if (!user || !user.is_admin) {
      wx.showModal({
        title: "无权限",
        content: "快捷发文仅限管理人员及内部人员使用。",
        showCancel: false,
        success: () => wx.navigateBack({ delta: 1 }),
      });
      return;
    }
    this.loadOaStatus();
  },

  async loadOaStatus() {
    try {
      const res = await api.request({ url: "/api/admin/wechat-oa/status" });
      this.setData({
        oaConfigured: Boolean(res.has_secret),
        oaAppId: res.wx_oa_appid || "wx49151001a12b381a",
        syncWechat: Boolean(res.has_secret),
      });
    } catch (_) {}
  },

  selectTemplate(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    const next = { templateId: id };
    if (id === "promo_red" && this.data.categoryIndex === 0) {
      next.categoryIndex = 1; // 招商信息
    }
    this.setData(next);
  },

  onInput(e) {
    const field = e.currentTarget.dataset.field;
    if (field) this.setData({ [field]: e.detail.value });
  },

  onCategoryChange(e) {
    this.setData({ categoryIndex: Number(e.detail.value) || 0 });
  },

  onTagChange(e) {
    this.setData({ tagIndex: Number(e.detail.value) || 0 });
  },

  onAccessChange(e) {
    this.setData({ accessIndex: Number(e.detail.value) || 0 });
  },

  onFooterSwitch(e) {
    this.setData({ includeFooter: Boolean(e.detail.value) });
  },

  onSyncWechatSwitch(e) {
    this.setData({ syncWechat: Boolean(e.detail.value) });
  },

  choosePhotos() {
    const remain = 9 - this.data.images.length;
    if (remain <= 0) return;
    wx.chooseMedia({
      count: remain,
      mediaType: ["image"],
      sourceType: ["album", "camera"],
      sizeType: ["compressed"],
      success: async (res) => {
        const files = res.tempFiles || [];
        if (!files.length) return;
        this.setData({ uploadingImg: true });
        wx.showLoading({ title: "正在上传图片...", mask: true });
        const uploaded = [];
        try {
          for (let i = 0; i < files.length; i += 1) {
            const up = await api.uploadFile({
              url: "/api/admin/upload",
              filePath: files[i].tempFilePath,
              name: "file",
            });
            if (up && up.path) {
              uploaded.push({
                path: up.path,
                previewUrl: api.toAbsUrl(up.path),
              });
            }
          }
          this.setData({ images: this.data.images.concat(uploaded) });
        } catch (err) {
          wx.showToast({ title: err.message || "部分图片上传失败", icon: "none" });
        } finally {
          wx.hideLoading();
          this.setData({ uploadingImg: false });
        }
      },
    });
  },

  setAsCover(e) {
    const idx = Number(e.currentTarget.dataset.index);
    if (!Number.isNaN(idx)) {
      this.setData({ coverIndex: idx });
      wx.showToast({ title: "已设为封面图", icon: "none" });
    }
  },

  removePhoto(e) {
    const idx = Number(e.currentTarget.dataset.index);
    const next = this.data.images.filter((_, i) => i !== idx);
    let coverIndex = this.data.coverIndex;
    if (coverIndex >= next.length) {
      coverIndex = Math.max(0, next.length - 1);
    }
    this.setData({ images: next, coverIndex });
  },

  async handleQuickPublish() {
    const title = (this.data.title || "").trim();
    const bodyText = (this.data.bodyText || "").trim();
    if (!title) {
      wx.showToast({ title: "请填写标题", icon: "none" });
      return;
    }
    if (!bodyText && !this.data.images.length) {
      wx.showToast({ title: "请填写正文内容或上传实景图片", icon: "none" });
      return;
    }

    const category = this.data.categoryValues[this.data.categoryIndex];
    const tag = category === "investment"
      ? this.data.investTags[this.data.tagIndex]
      : (this.data.customTag || "").trim();
    const downloadAccess = category === "auction"
      ? this.data.accessValues[this.data.accessIndex]
      : "paid";
    const imagePaths = this.data.images.map((x) => x.path);
    const coverImage = imagePaths[this.data.coverIndex] || imagePaths[0] || "";

    this.setData({ submitting: true });
    wx.showLoading({ title: this.data.syncWechat ? "全网发布中..." : "正在发布...", mask: true });
    try {
      const res = await api.request({
        url: "/api/admin/articles/quick-publish",
        method: "POST",
        data: {
          template_id: this.data.templateId,
          title,
          category,
          tag,
          body_text: bodyText,
          images: imagePaths,
          cover_image: coverImage,
          download_access: downloadAccess,
          include_footer: this.data.includeFooter,
          sync_wechat: this.data.syncWechat,
          meta: {
            doc_no: (this.data.docNo || "").trim(),
            price_info: (this.data.priceInfo || "").trim(),
          },
        },
      });
      wx.hideLoading();
      const articleId = res.article && res.article.id;
      const wxSync = res.wechat_sync || {};
      let content = "已成功发布至官网与小程序！";
      if (wxSync.attempted) {
        content = wxSync.ok
          ? `已发布至官网与小程序，并且${wxSync.message}！`
          : `官网与小程序已成功发布；但服务号暂未同步：${wxSync.message}`;
      }
      wx.showModal({
        title: "发布完成",
        content,
        confirmText: "查看效果",
        cancelText: "继续发文",
        success: (mRes) => {
          this.setData({
            title: "",
            docNo: "",
            priceInfo: "",
            bodyText: "",
            images: [],
            coverIndex: 0,
          });
          if (mRes.confirm && articleId) {
            wx.redirectTo({ url: `/pages/article/article?id=${articleId}` });
          }
        },
      });
    } catch (err) {
      wx.hideLoading();
      wx.showModal({
        title: "发布失败",
        content: err.message || "请检查网络或重试",
        showCancel: false,
      });
    } finally {
      this.setData({ submitting: false });
    }
  },
});

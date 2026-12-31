const api = require("../../utils/api");

Page({
  data: {
    tab: "login",
    returnBack: false,
    submitting: false,
    loginUsername: "",
    loginPassword: "",
    regCompany: "",
    regName: "",
    regPhone: "",
    regPassword: "",
    regConfirm: "",
  },

  onLoad(options) {
    if (options && options.tab === "register") {
      this.setData({ tab: "register" });
    }
    if (options && options.returnBack === "1") {
      this.setData({ returnBack: true });
    }
  },

  switchTab(e) {
    this.setData({ tab: e.currentTarget.dataset.tab || "login" });
  },

  onInput(e) {
    const field = e.currentTarget.dataset.field;
    if (field) {
      this.setData({ [field]: e.detail.value });
    }
  },

  async handleLogin() {
    const username = (this.data.loginUsername || "").trim();
    const password = this.data.loginPassword || "";
    if (!username || !password) {
      wx.showToast({ title: "请输入账号和密码", icon: "none" });
      return;
    }
    this.setData({ submitting: true });
    try {
      const res = await api.request({
        url: "/api/auth/login",
        method: "POST",
        data: { username, password },
      });
      if (res.token) {
        api.setToken(res.token);
      }
      if (res.user) {
        api.setCachedUser(res.user);
        const app = getApp();
        if (app && app.globalData) {
          app.globalData.user = res.user;
        }
      }
      wx.showToast({ title: "登录成功", icon: "success" });
      setTimeout(() => {
        if (this.data.returnBack) {
          wx.navigateBack({ delta: 1 });
        } else {
          wx.switchTab({ url: "/pages/mine/mine" });
        }
      }, 500);
    } catch (err) {
      wx.showModal({
        title: "登录提示",
        content: err.message || "账号或密码错误",
        showCancel: false,
      });
    } finally {
      this.setData({ submitting: false });
    }
  },

  async handleRegister() {
    const company = (this.data.regCompany || "").trim();
    const displayName = (this.data.regName || "").trim();
    const phone = (this.data.regPhone || "").trim();
    const password = this.data.regPassword || "";
    const confirm = this.data.regConfirm || "";

    if (!company || !displayName || !phone || !password) {
      wx.showToast({ title: "请完整填写注册信息", icon: "none" });
      return;
    }
    if (!/^1[3-9]\d{9}$/.test(phone)) {
      wx.showToast({ title: "请输入正确的 11 位手机号", icon: "none" });
      return;
    }
    if (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
      wx.showToast({ title: "密码至少 8 位且含字母和数字", icon: "none" });
      return;
    }
    if (password !== confirm) {
      wx.showToast({ title: "两次输入的密码不一致", icon: "none" });
      return;
    }

    this.setData({ submitting: true });
    try {
      const res = await api.request({
        url: "/api/auth/register",
        method: "POST",
        data: {
          company,
          display_name: displayName,
          phone,
          password,
        },
      });
      this.setData({
        regCompany: "",
        regName: "",
        regPhone: "",
        regPassword: "",
        regConfirm: "",
        tab: "login",
        loginUsername: phone,
      });
      wx.showModal({
        title: "注册申请已提交",
        content: res.message || "请等待工作人员审核通过后使用手机号登录。",
        showCancel: false,
      });
    } catch (err) {
      wx.showModal({
        title: "注册失败",
        content: err.message || "请稍后重试",
        showCancel: false,
      });
    } finally {
      this.setData({ submitting: false });
    }
  },

  callService() {
    wx.makePhoneCall({ phoneNumber: "15963107578" });
  },
});

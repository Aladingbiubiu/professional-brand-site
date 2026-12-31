const api = require("./utils/api");

App({
  globalData: {
    user: null,
    baseUrl: api.BASE_URL,
  },

  onLaunch() {
    const cached = api.getCachedUser();
    if (cached) {
      this.globalData.user = cached;
    }
    this.syncSession();
  },

  async syncSession() {
    const token = api.getToken();
    if (!token) {
      this.globalData.user = null;
      return null;
    }
    try {
      const res = await api.request({ url: "/api/auth/me" });
      if (res && res.user) {
        this.globalData.user = res.user;
        api.setCachedUser(res.user);
        return res.user;
      }
      api.clearAuth();
      this.globalData.user = null;
      return null;
    } catch (_) {
      return this.globalData.user;
    }
  },
});

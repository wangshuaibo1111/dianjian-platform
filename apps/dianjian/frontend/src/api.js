const TOKEN_KEY = "dianjian_token";

export function getToken() {
  return sessionStorage.getItem(TOKEN_KEY) || "";
}

export function setToken(token) {
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  else sessionStorage.removeItem(TOKEN_KEY);
}

export async function request(path, { method = "GET", body, auth = true } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const token = getToken();
  if (auth && token) headers.Authorization = token;
  const response = await fetch(`/api${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "same-origin",
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok || payload.success === false) {
    const detail = payload.errorMsg || payload.detail;
    const message =
      typeof detail === "string"
        ? detail
        : detail?.message || `请求失败（HTTP ${response.status}）`;
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return payload.data;
}

export async function sendLoginCode(phone) {
  await request(`/user/code?phone=${encodeURIComponent(phone)}`, {
    method: "POST",
    auth: false,
  });
  try {
    const data = await request(
      `/user/code/demo?phone=${encodeURIComponent(phone)}`,
      { auth: false },
    );
    return data?.code || "";
  } catch {
    return "";
  }
}

export function loginWithCode(phone, code) {
  return request("/user/login", {
    method: "POST",
    body: { phone, code },
    auth: false,
  });
}

export function getMe() {
  return request("/user/me");
}

export function listOrders() {
  return request("/voucher-order/list");
}

export function issueHandoffTicket() {
  return request("/user/handoff/ticket", { method: "POST" });
}

export async function logout() {
  try {
    await request("/user/logout", { method: "POST" });
  } catch {
    // 本地登录态已清即可
  }
  setToken("");
}

export function getShopTypes() {
  return request("/shop-type/list");
}

export function getShopsByType(typeId, current = 1) {
  const params = new URLSearchParams({ typeId: String(typeId), current: String(current) });
  return request(`/shop/of/type?${params}`);
}

export function searchShops(name, current = 1) {
  const params = new URLSearchParams({ name: name || "", current: String(current) });
  return request(`/shop/of/name?${params}`);
}

export function getShop(id) {
  return request(`/shop/${id}`);
}

export function getVouchers(shopId) {
  return request(`/voucher/list/${shopId}`);
}

export function seckill(voucherId) {
  return request(`/voucher-order/seckill/${voucherId}`, { method: "POST" });
}

export function getHotBlogs(current = 1) {
  return request(`/blog/hot?current=${current}`);
}

export function getBlog(id) {
  return request(`/blog/${id}`);
}

export function likeBlog(id) {
  return request(`/blog/like/${id}`, { method: "PUT" });
}

export function getBlogLikes(id) {
  return request(`/blog/likes/${id}`);
}

export function saveBlog(payload) {
  return request("/blog", { method: "POST", body: payload });
}

export function getMyBlogs(current = 1) {
  return request(`/blog/of/me?current=${current}`);
}

export function getBlogsOfUser(id, current = 1) {
  return request(`/blog/of/user?id=${id}&current=${current}`);
}

export function getFollowFeed(lastId, offset = 0) {
  return request(`/blog/of/follow?lastId=${lastId}&offset=${offset}`);
}

export function getUser(id) {
  return request(`/user/${id}`);
}

export function getUserInfo(id) {
  return request(`/user/info/${id}`);
}

export function signIn() {
  return request("/user/sign", { method: "POST" });
}

export function getSignCount() {
  return request("/user/sign/count");
}

export function followUser(id, isFollow) {
  return request(`/follow/${id}/${isFollow}`, { method: "PUT" });
}

export function isFollowing(id) {
  return request(`/follow/or/not/${id}`);
}

export function commonFollows(id) {
  return request(`/follow/common/${id}`);
}

export function payOrder(orderId) {
  return request(`/voucher-order/pay/${orderId}`, { method: "POST" });
}

export function getSignStatus() {
  return request("/user/sign/status");
}

export function getNearbyShops(x, y, limit = 10) {
  const params = new URLSearchParams({ x: String(x), y: String(y), limit: String(limit) });
  return request(`/shop/nearby?${params}`);
}

export async function uploadBlogImage(file) {
  const form = new FormData();
  form.append("file", file);
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = token;
  const response = await fetch("/api/upload/blog", {
    method: "POST",
    headers,
    body: form,
    credentials: "same-origin",
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok || payload.success === false) {
    throw new Error(payload.errorMsg || `图片上传失败（HTTP ${response.status}）`);
  }
  return payload.data;
}

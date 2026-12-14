# 店见 · PC Web 前台

dianjian 的 PC 端 Web 前台，React 19 + Vite 8 + 原生 CSS。
覆盖登录、发现好店、店铺详情、优惠券/秒杀、探店笔记、个人中心、订单和售后 Agent 入口。

![首页](docs/home.png)

## 页面

| 路由 | 页面 | 说明 |
|---|---|---|
| `/` | 首页 | Hero、附近好店、热门笔记、最近订单 |
| `/shops` | 发现好店 | 类型筛选、店名搜索、店铺卡片 |
| `/shop/:id` | 店铺详情 | 店铺信息、优惠券、秒杀、该店笔记 |
| `/blogs` | 探店笔记 | 热门 / 关注 / 我的，点赞 |
| `/blog/:id` | 笔记详情 | 正文、图片、作者关注、点赞 |
| `/blog/edit` | 发布笔记 | 标题、正文、关联店铺、图片 URL |
| `/profile` | 个人中心 | 用户信息、签到、我的笔记、订单入口 |
| `/orders` | 我的订单 | 状态筛选、模拟支付、去售后 |
| `/login` | 登录 | 手机号 + 验证码，演示环境自动填码 |

![发现好店](docs/shops.png)

![店铺详情](docs/shop-detail.png)

![探店笔记](docs/blogs.png)

![个人中心](docs/profile.png)

## 技术栈

- React 19 + Vite 8
- 原生 CSS，响应式 PC 布局
- 同源 `/api` 反代到 Java 8081
- 无 UI 框架依赖

## 设计文档

完整的功能地图、PC 设计规范、GitHub 项目相似度评估和验收记录见：

**[DESIGN.md](DESIGN.md)**

GitHub 参考结论：

- 主要设计参考：[qiuuchan/vue3-ecommerce-fullstack](https://github.com/qiuuchan/vue3-ecommerce-fullstack)（MIT，PC 商城）；
- 功能清单参考：[newbee-ltd/newbee-mall](https://github.com/newbee-ltd/newbee-mall)（GPL-3.0，只做功能对照）；
- 页面结构参考：[Xu-Jia-Yue/Vue3_RabbitMall](https://github.com/Xu-Jia-Yue/Vue3_RabbitMall)（未声明许可证，只看设计，不复制代码）。

> 没有直接复制第三方代码；本项目是 React + 原生 CSS 重写。

## 本地开发

```bash
cd D:/Code/dianjian/frontend
npm install
npm run dev
```

开发地址：`http://localhost:5174`，Vite 代理 `/api` 到 `http://127.0.0.1:8081`。

## 构建与部署

```bash
npm run build
cd D:/Code/portfolio-demo
docker compose up -d dianjian-web
```

`dianjian-web` 将 `frontend/dist` 挂载到 Nginx，并把 `/api/*` 反代到 `dianjian-app:8081`。

访问：`http://localhost:8082/`

## 演示验证码

`portfolio-demo` 的 `dianjian-app` 设置 `DEMO_LOGIN_ENABLED=true` 时，
登录页发送验证码后会自动填入；生产必须关闭。

## 说明

- 原 店见后端的购物模型是优惠券/秒杀券直接下单，没有购物车接口，因此没有购物车页；
- 博客评论 Controller 为空，没有评论接口，因此没有评论模块；
- 秒杀失败、库存不足、一人一单等错误由后端返回，前端用 toast 原样提示；
- 本地没有真实支付通道，待支付订单在订单页提供「模拟支付」，支付后即可走售后流程；
- 订单和退款仍以 dianjian Java 权威层为准，售后 Agent 只是交互入口。

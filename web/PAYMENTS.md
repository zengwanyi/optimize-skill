# 冻干充值配置

本地开发默认关闭收银台。新账号和升级前的账号各获一次 6 冻干。每份备选稿预扣 1 冻干，失败退回，重试时重新预扣。选段改写与评分暂不计费。

当前采用 Stripe Checkout 单次购买，每包 20 冻干，默认售价人民币 5.00 元。部署时给服务进程设置以下环境变量，然后重启。

| 变量 | 用途 |
| --- | --- |
| SCRIPTCAT_PUBLIC_URL | 本项目使用 https://scriptcat.tailc8a4a1.ts.net |
| SCRIPTCAT_PACK_CENTS | 可选价格覆盖，单位为分，默认 500 |
| STRIPE_SECRET_KEY | 服务端 Stripe API 密钥 |
| STRIPE_WEBHOOK_SECRET | 当前端点的 Stripe 签名密钥 |

将站点通过 HTTPS 反向代理到本地服务。在 Stripe 配置通知端点 `/api/stripe-webhook`，订阅 `checkout.session.completed` 和 `checkout.session.async_payment_succeeded`。用测试模式完成付款、返回、到账和重复投递验证后，再切换到对应的正式密钥和端点。当前版本只处理充值到账，退款及拒付需要人工对账处理。

成功付款回到钱包时，服务端会向 Stripe 查询 Checkout Session，校验当前用户、本地订单、币种、金额和支付状态。回调和返回页面共用同一笔到账记录。用户可随时点击「刷新余额」查看最新收支。

客服入口位于侧栏底部。运营人员可在服务器上运行 `python -m web.support` 查看待回复工单，再运行 `python -m web.support --reply 工单编号` 输入回复。用户再次打开客服中心即可看到回复。

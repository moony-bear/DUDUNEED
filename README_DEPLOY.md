# 微信读书阅读体检生成器 - 部署说明

这个版本已经改成单服务部署模式：

- 一个公网 HTTPS 链接同时提供网页和接口
- 用户在手机浏览器里打开后，输入自己的 `wrk-...` key 即可生成报告
- 不依赖本地 `127.0.0.1`

## 推荐部署平台

优先推荐 `Railway`，因为这套代码是单个 Python Web 服务，直接部署最省事。

部署完成后，你会得到一个类似下面的公网地址：

```text
https://your-project.up.railway.app
```

用户直接访问这个地址即可，安卓手机浏览器可直接打开。

## 目录说明

- `easy_report_server.py`：主服务，负责页面和 `/api/report`
- `weread_easy_report.html`：手机端网页
- `Procfile`：Railway/Heroku 风格启动命令
- `railway.json`：Railway 部署配置
- `runtime.txt`：Python 版本

## 部署到 Railway

### 1. 上传到 GitHub

在项目目录执行：

```bash
git init
git add .
git commit -m "init weread report app"
```

然后把仓库推到 GitHub。

### 2. 在 Railway 新建项目

1. 打开 Railway
2. 选择 `New Project`
3. 选择 `Deploy from GitHub repo`
4. 选择这个仓库

Railway 会自动识别 `Procfile` 或 `railway.json` 并启动：

```bash
python easy_report_server.py
```

### 3. 设置环境变量

默认不需要必须的环境变量。

可选环境变量：

- `HOST=0.0.0.0`
- `PORT`：Railway 会自动注入，一般不用手填
- `CORS_ALLOW_ORIGIN`：只有在你未来把前端和后端拆开部署时才需要配置

## 部署完成后的访问方式

部署后直接访问：

```text
https://你的域名/
```

首页就会打开生成器页面。

健康检查地址：

```text
https://你的域名/health
```

返回：

```json
{"ok":true,"service":"weread-report"}
```

## 安卓手机使用方式

最推荐这样发给别人：

1. 把公网 HTTPS 链接发给对方
2. 对方用微信内置浏览器、Chrome、系统浏览器都可以打开
3. 输入自己的微信读书 key
4. 点“生成我的报告”
5. 生成后直接截图发小红书

## 安全建议

- 不要记录用户的 key
- 不要把 key 写入数据库
- 不要缓存原始阅读数据
- 可以在页面文案中明确说明“key 仅用于本次生成”

## 以后如果要继续升级

建议下一步可做：

- 导出当前报告为单独 HTML
- 生成分享图或长图
- 增加“同作者线 / 同流派线 / 同主题线”三组兴趣书单
- 自定义域名，例如 `read.yourdomain.com`

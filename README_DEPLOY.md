# 微信读书阅读体检生成器 - 部署说明

这个版本已经改成单服务部署模式：

- 一个公网 HTTPS 链接同时提供网页和接口
- 用户在手机浏览器里打开后，输入自己的 `wrk-...` key 即可生成报告
- 不依赖本地 `127.0.0.1`

## 推荐部署平台

优先推荐 `Railway`，因为这套代码是单个 Python Web 服务，直接部署最省事（但不同时间点 Railway 的免费额度/政策可能会变化）。

部署完成后，你会得到一个类似下面的公网地址：

```text
https://your-project.up.railway.app
```

用户直接访问这个地址即可，安卓手机浏览器可直接打开。

## 不付费的部署选择

如果你希望尽量不花钱，建议优先考虑下面两类：

- `Render`：支持直接部署 Python Web 服务，部署后同样是一个 HTTPS 链接（免费档可能会休眠，首次打开会慢一点）。
- `Hugging Face Spaces (Docker)`：也能免费跑一个小服务（需要用 Docker 方式配置，稍微折腾一点）。

不建议直接用 `Vercel` 来跑当前这份 Python 服务：Vercel 更适合静态站点 + Node/Edge 的 Serverless Function；要在 Vercel 上实现同样能力，通常需要把后端接口改写成 JS/TS 的函数形式（不是不能做，但会比当前方案多一轮改造）。

## 部署到 Render（免费档也可用）

前提：先把项目上传到 GitHub（见下方 Railway 的“上传到 GitHub”，同样适用）。

1. 打开 Render，选择 `New` → `Web Service`
2. 选择 `Connect a repository`，授权并选择你的 GitHub 仓库
3. 关键配置填写：
   - Runtime：Python
   - Build Command：`pip install -r requirements.txt`
   - Start Command：`python easy_report_server.py`
4. 创建后等待部署完成，Render 会给一个形如下面的 HTTPS 链接：

```text
https://your-service.onrender.com
```

访问 `https://your-service.onrender.com/` 即可打开页面，`/health` 可用于健康检查。

如果你看到 Render 报错 `Could not open requirements file: requirements.txt`，说明仓库里缺少 `requirements.txt`。这个项目后端只用 Python 标准库，所以这里提供了一个空的 `requirements.txt` 作为兼容文件，保证 Render 默认构建流程可以通过。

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

# 手机独立使用：免费云端部署指南（无需开电脑）

本工具已准备好 **Docker + 登录密码 + HTTPS（由云平台自动提供）+ 手机 PWA 桌面图标 + 云端 Tesseract 中文 OCR**，部署后用手机 5G/Wi-Fi 随时打开，完全不需要依靠电脑。

---

## 准备步骤：上传代码到你自己的 **私有 GitHub 仓库**

1. 登录 [GitHub](https://github.com) 新建一个 **Private（私有）** 仓库（例如 `alipay-fund-quant`）。
2. 将本项目文件夹中的代码推送上去（`.gitignore` 已自动排除 `data/` 目录，**不会上传你的本机持仓和 API Key**）。

---

## 方式一：Render 免费部署（推荐，自带 Blueprint）

1. 用 GitHub 账号登录 [Render](https://render.com)。
2. 点击 **New → Blueprint**，选择刚才新建的私有仓库（Render 会自动读取 [render.yaml](render.yaml) 和 [Dockerfile](Dockerfile)）。
3. 部署时填写环境变量：
   - **`APP_PASSWORD`**（**必填**）：设置你自己的登录密码，保护私人持仓隐私。
   - **`GEMINI_API_KEY`**（可选）：如果想要超高准确率云端视觉模型识别持仓截图，可填入免费申请的 Gemini API Key；留空则自动使用内置免费的 **Tesseract 中文 OCR**。
4. 等待约 2~3 分钟构建完成，Render 会给你一个专属 **`https://xxx.onrender.com`** 地址。

> ⚠️ **Render 免费版两个小说明**：
> - 无访问 15 分钟后会休眠，下次打开需要等待约 20~40 秒冷启动。
> - 免费实例重启/重新部署时本地 `data/` 会重置（如想永久保存持仓，可用 **导出 CSV** 备份，或升级挂载 Persistent Disk，或使用 Railway 免费体验额度挂载 Volume）。

---

## 方式二：Railway 部署（冷启动更快、支持持久化 Volume）

1. 登录 [Railway](https://railway.app) → **New Project → Deploy from GitHub Repo**。
2. Railway 会自动识别 [railway.json](railway.json) 和 [Dockerfile](Dockerfile)。
3. 在 **Variables** 添加：
   - `APP_PASSWORD` = 你的访问密码
   - `CLOUD` = `1`
   - `DATA_DIR` = `/app/data`
   - `GEMINI_API_KEY` = （可选）
4. 如需重启不丢持仓：在 **Volumes** 中添加一个 Volume 挂载到 `/app/data`。
5. 在 **Settings → Networking → Generate Domain** 生成手机可访问的 HTTPS 网址。

---

## 手机端安装为“独立 App”（PWA）

- **iPhone（Safari）**：打开云端网址 → 输入密码登录 → 点底部分享按钮 `↑` → **添加到主屏幕**。
- **Android（Chrome / Edge）**：打开云端网址 → 输入密码登录 → 点右上角菜单 `⋮` → **安装应用 / 添加到主屏幕**。

登录后会话有效期为 **30 天**，不用每次打开都输密码；平时直接从手机桌面点开「基金量化」图标就能：
1. 点 **「🔄 刷新实时行情」** 与 **「📰 刷新今日消息」** 获取云端最新净值与新闻
2. 点 **「📷 上传截图导入」** 直接从手机相册选支付宝截图同步持仓
3. 在 **「🗓️ 每日调仓与消息」** 查看当天加仓/减仓/止盈建议

# Emby 自动签到工具

一个支持多用户、多机器人、多策略的 Telegram 自动签到工具，特别适配了多个 Emby 社区的签到机器人。

## 主要功能

*   **Web 界面**：提供简单易用的网页来进行所有配置。
*   **多用户管理**：支持多个 Telegram 账号同时运行。
*   **定时任务**：可自定义每个签到任务的执行时间。
*   **多种签到策略**：内置多种策略以适应不同机器人的签到方式。
*   **图片验证码识别**：支持接入大语言模型（LLM）的 Vision API 来自动识别图片验证码。

## 签到策略说明

您可以根据不同机器人或频道的签到要求，在创建任务时选择合适的策略：

| 策略名称 | 描述 |
| :--- | :--- |
| **发送签到指令** | 最简单的策略，直接向机器人发送指定的命令`/checkin`。 |
| **点击签到按钮** | 发送 `/start` 后，点击响应消息中的“签到”按钮，适用于大部分简单签到机器人。 |
| **签到按钮+验证** | 点击签到按钮后，需要完成数学计算题验证。 |
| **checkin+图片识别** | 发送 `/checkin` 后，识别图片验证码并点击对应选项。需要先完成 LLM API 设置。 |
| **发送自定义消息** | 向指定的群组或频道发送自定义内容，通常用于“冒泡”或发言任务。 |

在 Web「LLM API 设置」中选择 **Chat Completions** 或 **Decisions**，填写支持该接口图片输入的模型，再点击「测试模型并保存」。旧配置默认使用 Chat Completions。

## 已适配的 Emby 社群

本工具通过支持以下社群的签到机器人来完成签到。请根据不同机器人的要求，在任务设置中选择合适的签到策略。

*   HKA Emby
*   Beebi（比比）
*   YounoEmby
*   69云机场
*   终点站

## 部署指南

您可以使用 Docker 和 Docker Compose 轻松部署此应用程序。

### 先决条件

*   [Docker](https://docs.docker.com/get-docker/)
*   [Docker Compose](https://docs.docker.com/compose/install/) (通常随 Docker 一起安装)

#### 官方一键脚本

```bash
bash <(curl -fsSL https://get.docker.com)
```

### 部署步骤

1.  **克隆或下载项目**
    ```bash
    git clone https://github.com/hkfires/Emby-Auto-Checkin.git
    cd Emby-Auto-Checkin
    ```

2.  **构建并运行容器**
    ```bash
    docker compose up -d
    ```
    这个命令会构建并启动容器。

3.  **访问应用程序**
    一旦容器成功启动，您可以通过浏览器访问 `http://服务器IP:5055` 来使用 Web 界面。

### 架构简介

本项目采用多容器架构，由 `docker-compose` 进行编排，包含以下三个主要服务：

1.  **WebApp (`webapp`)**: 提供用户操作的 Web 界面，运行在 5055 端口。
2.  **Scheduler (`scheduler`)**: 负责执行所有定时签到任务。
3.  **Telegram Service (`tgservice`)**: 核心服务，负责维护与 Telegram 的长连接，并提供 API 供其他服务调用。

### 数据持久化

应用程序的所有持久化数据（包括主配置文件 `config_data.json`、日志数据库以及所有用户的 Telegram 会话文件 `.session`）都存储在项目根目录的 `data/` 文件夹中。

## 签到失败通知

在 Web「通知设置」中填写 Bot Token 和 Chat ID，启用并发送测试通知。私聊接收者需先向机器人发送 `/start`。

默认仅允许 `https://api.telegram.org`。自定义反代必须由服务器管理员在 **webapp 和 scheduler 两个服务**的环境变量中加入白名单，例如：

```yaml
environment:
  - NOTIFICATION_TRUSTED_ORIGINS=https://tg-proxy.example.com
```

多个基础地址用逗号分隔，仅支持 HTTPS origin（可含端口，不含路径、查询参数或凭据）。即使在白名单内，也禁止连接私网、回环、链路本地等非公网地址。请求使用经过检查的固定 IP，保留原域名进行 TLS 验证，不跟随重定向、不使用 HTTP(S)_PROXY 环境变量。请只信任能够接收 Bot Token 的反代。

通知失败不修改已完成的签到结果；任务返回独立的 `notification_error` 错误码，并在 `data/checkin_log.db` 的 `notification_failures` 表和 ERROR 日志中记录任务标识、来源及错误码。测试通知 API 以 HTTP 400（配置/目标被禁止）或 502（网络、协议或 API 拒绝）明确报告失败。无效 JSON 属于 `protocol_error`，不会当作普通 API 拒绝处理。

## 日常维护

### 停止容器

```bash
docker compose down
```

### 查看日志

```bash
docker compose logs -f
```

### 更新程序

```bash
bash update.sh

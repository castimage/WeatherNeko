# WeatherNeko 项目约定

## 项目

- Home Assistant 自定义集成，domain `weather_neko`，HACS 自定义仓库安装。
- 数据来自 `weather.com.cn` 页面与 JSON 接口，无官方 API；解析器必须容忍字段缺失和页面改版。
- 开发项目 `F:\WeatherNeko`，测试项目 `F:\WeatherNekoTest`，conda 环境 `hacs-dev`（HA 2026.12.2）。
- 一个城市或区县一个 config entry；主实体 weather；每条预警一个动态 sensor，可按级别和类型筛选。
- 产品定位优先预警自动化：稳定的 `binary_sensor` 和预警数量实体是自动化入口，动态 sensor 只做逐条详情。
- 深度使用站点数据：实况、15 天日预报、逐小时预报、分钟级降水、30 项生活指数、24 小时观测统计、AQI/PM2.5/降水/限行、全国预警列表与详情。
- 行政区划库裁剪到省/市/县三级，随集成打包；预警按行政编码层级匹配。
- 提交由用户手动完成；完成到可提交阶段输出改动摘要。

## 约定

1. 先查官方文档、HACS 规范和现有实现，确认有可复用代码再写，不重复造轮子。
2. 代码、配置、翻译、注释修改后同步受影响文档：`README.md`、`AGENTS.md`、`custom_components/weather_neko/translations/*.json`、`custom_components/weather_neko/manifest.json`、`hacs.json`、测试。改完 grep 旧表述确认无残留。
3. 注释按项目代码层次：简洁、直达关键、零修饰；类和函数级写参数与逻辑，关键分支写因果；不写历史修复和“为什么……”自问句；不写“设计要点/注意”这类标签导语；不用 markdown（行内反引号包标识符除外）；不用 HTML 标签；段注释不留序号；`*`、`//` 后一个空格；缩写小写（配置值与环境变量除外）；不引用章节编号，不提外部项目名。
4. 临时脚本与文件用毕即删，不在工作目录留一次性产物。
5. 依赖取舍：优先成熟库；自实现只保留项目特有的协议与状态机。新增依赖锁版本并同步依赖清单；旧注释里“免 X/自实现/无新依赖”的说法随文件清理。
6. 敏感值：会上传 GitHub 的源码、模板、脚本、文档禁止出现真实 IP、域名、账号、口令、DB 口令、token、私钥、设备标识；统一 `<...>` 占位或环境变量。`.env`、`deploy/secrets`、`tool/` 中的值不能当默认值写进源码。提交前扫 IP、口令、token、私钥头。
7. 半自动协作：完成至可提交阶段输出当前改动摘要，由用户手动提交。

## 常用命令

```powershell
# HA 版本
D:\anaconda\envs\hacs-dev\python.exe -c "import homeassistant.const as c; print(c.__version__)"

# 解析器测试（独立 venv）
.\.venv-test\Scripts\python.exe -m pytest -q

# 集成测试（HA 2026.10.4 + pytest-hacc 0.13.375，不能与 2026.12.2 共用一个 venv）
~/hacc-venv/bin/python -m pytest tests/integration -q

# 本地 HA 开发实例（Windows 原生不支持，使用 WSL 或容器）
# config/configuration.yaml 与 config/custom_components 仅用于本地验证
```

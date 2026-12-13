# WeatherNeko

Home Assistant 天气集成，数据来自 [weather.com.cn](https://www.weather.com.cn)。一个城市或区县一个配置条目，覆盖实况、15 天日预报、逐小时预报、分钟级降水、生活指数和气象预警，并提供预警自动化实体。

## 功能

- 实况：温度、湿度、气压、能见度、风向风力、天气现象、AQI、PM2.5、24 小时降水、尾号限行。
- 预报：15 天日预报；约 180 小时逐小时预报（后段为 3 小时粒度）；日/夜两段预报。
- 生活指数：30 项指数以 `life_indices` 属性暴露。
- 24 小时观测：3 小时温度变化、24 小时最高/最低温。
- 分钟级降水：未来 2 小时降水摘要、时间轴和强度，来自 `mpf_v3`。
- 预警：按行政区划层级过滤，可按预警级别和类型筛选；每条符合条件的预警一个动态 `sensor`，另有稳定的预警开关和数量传感器，方便自动化。
- 预警自动化：`binary_sensor.<地区>_气象预警` 在任意过滤后的预警生效时为 `on`，属性含最高级别、类型、标题和结构化列表。
- 城市/区县搜索：支持中文名、带“区/县”后缀的名称、拼音和 9 位天气城市码。

## 安装

### HACS 自定义仓库

1. HACS → 集成 → 右上角菜单 → 自定义仓库。
2. 添加 `https://github.com/castimage/WeatherNeko`，类别选“集成”。
3. 下载 `WeatherNeko`，重启 Home Assistant。
4. 设置 → 设备与服务 → 添加集成 → 搜索 `WeatherNeko`。
5. 输入城市、区县名（如 `北京`、`海淀区`、`宁武县`）或 9 位城市码（如 `101010200`），选择结果。

### 手动安装

把 `custom_components/weather_neko` 复制到 Home Assistant 配置目录的 `custom_components/` 下，重启，然后按上面的步骤添加集成。

## 配置项

| 选项 | 默认 | 说明 |
| --- | --- | --- |
| 刷新间隔 | 10 分钟 | 5–120 分钟 |
| 包含下级行政区预警 | 开 | 关闭后只显示本级及上级发布的预警 |
| 获取预警详情 | 开 | 关闭后只使用列表标题和级别，减少请求 |
| 最多预警数量 | 20 | 1–50，级别/类型过滤后按级别和发布时间排序 |
| 预警级别 | 全部 | 多选；全部取消则不生成逐条预警传感器（稳定开关和数量实体保留） |
| 预警类型 | 全部 | 逗号分隔，按类型名或标题包含匹配；留空表示全部 |
| 日预报天数 | 7 | 1–15 天 |

## 实体

- `weather.<地区>`：天气实体，支持日预报和逐小时预报。
- `binary_sensor.<地区>_气象预警`：稳定实体；有任意过滤后的预警时为 `on`，否则为 `off`。属性：`alarm_count`、`highest_level`、`highest_level_code`、`level_counts`、`alarm_types`、`alarm_titles`、`alarms`。
- `sensor.<地区>_预警数量`：稳定数字实体，状态为当前过滤后的预警数量，属性同上。
- `sensor.<地区>_最高预警级别`：稳定实体，状态为最高级别中文名，无预警时为 `无`。
- `sensor.<地区>_分钟降水`：未来 2 小时降水摘要；属性 `precipitation_type`、`max_rate`、`has_precipitation`、`times`、`values`。
- `sensor.<地区>_<类型>_<级别>`：每条符合条件的当前预警一个，状态为预警级别（蓝色/黄色/橙色/红色/白色），属性包含正文、发布时间、结束时间、发布机构区域和详情链接。

预警实体随预警出现和解除自动创建、删除。显示名称使用中文，实体 ID 由显示名称生成；唯一 ID 由城市码和预警编号组成，预警更新会生成新编号并替换旧实体。

### 预警自动化示例

```yaml
automation:
  - alias: 北京气象预警通知
    trigger:
      - platform: state
        entity_id: binary_sensor.北京_气象预警
        to: "on"
    action:
      - service: notify.notify
        data:
          title: >-
            {{ state_attr('binary_sensor.北京_气象预警', 'highest_level') }}气象预警
          message: >-
            {{ state_attr('binary_sensor.北京_气象预警', 'alarm_titles') | join('；') }}
```

级别和类型过滤在排序、截断之前执行，因此稀有类型不会因为 `max_alerts` 截断而漏掉。`level_counts` 提供蓝/黄/橙/红/白各级别当前数量，`sensor.<地区>_最高预警级别` 可直接作为自动化触发条件。

## 卡片兼容

天气实体实现了 Home Assistant 标准的 `FORECAST_DAILY`、`FORECAST_HOURLY` 和 `FORECAST_TWICE_DAILY`，支持 `weather.get_forecasts`：

```yaml
service: weather.get_forecasts
target:
  entity_id: weather.北京
data:
  type: daily
```

内置天气卡片直接使用 `weather.<地区>`；`custom:weather-chart-card`、`custom:clock-weather-card` 等读取标准预报服务的卡片也可直接使用。日预报含白天/夜间天气码，逐小时含温度、风速和风向，`attribution` 显示 `weather.com.cn`。

不支持 2024.3 起已废弃的 `forecast` 状态属性；旧卡片请升级到使用 `weather.get_forecasts` 的版本。

## 数据与限制

- 非官方接口，页面结构或字段可能变化；解析失败时实体变为不可用并自动重试，不会让整个集成崩溃。
- 日预报最多 15 天（含今天），来自 `weixinfc`；逐小时来自 `wap_180h`，最长约 180 小时，末段为 3 小时粒度。接口失败时分别回退到 `weather_index` 的 5 天预报和 7 天页面的 3 小时预报。
- 分钟级降水先用 `geong` 查询站点经纬度，再请求 `mpf_v3`；失败时该传感器显示未知，不影响其他实体。
- 预警来自全国预警列表，按行政区划编码匹配；边界区域可能同时收到上级和本级预警。
- 请求直接发往 `weather.com.cn`，不经过第三方；请遵守数据提供方的使用条款。
- 不包含 40 天趋势、雷达回波、台风路径等独立产品；核心天气、预报、生活指数和预警已覆盖。
- 建议不要将刷新间隔设得过短，避免对站点造成压力。

## 开发

- Python 3.14，Home Assistant 2026.12.2。
- 解析器测试使用独立 venv：

```powershell
python -m venv .venv-test
.\.venv-test\Scripts\python.exe -m pip install pytest ruff
.\.venv-test\Scripts\python.exe -m pytest -q
.\.venv-test\Scripts\python.exe -m ruff check custom_components tests conftest.py
```

- 集成测试需要 `pytest-homeassistant-custom-component`。当前插件版本 0.13.375 对应 Home Assistant 2026.10.4，不能装在 2026.12.2 环境；两者分开建 venv：

```bash
python -m pytest tests/integration -q
```

`config/` 仅用于本地验证，不随 HACS 安装包发布。运行前把仓库的 `custom_components` 链接到 `config/custom_components`；`config/.storage`、日志和数据库由 Home Assistant 生成，已忽略。

## License

MIT

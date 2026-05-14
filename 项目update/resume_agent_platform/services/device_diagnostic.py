"""
这个模块是设备诊断工具服务，负责把用户问题和月度业务报表转换成可解释的初步诊断结果。

主要职责包括：
1. 根据用户问题和报表文本判断问题类型，例如漏扫、避障、回充、耗材、拖地和宠物场景。
2. 从报表字段中提取覆盖率、失败次数、寿命百分比、衰减比例等证据。
3. 用确定性规则判断严重程度，避免让模型凭空下结论。
4. 输出结构化诊断结果，交给 AgentRuntime 作为工具观察。

这里单独拆成服务，是为了让 AgentRuntime 继续只负责“什么时候调工具”，
而不是把具体诊断规则也塞进 Agent 主链路里。
"""

from __future__ import annotations  # 开启类型标注延迟解析；这样 `dict[str, Any]` 这类标注不会在模块导入时立刻求值

import re  # 导入正则表达式工具；后面用 `re.search()` 从报表文本里提取百分比、次数和剩余天数
from typing import Any  # 导入任意类型标注；报表和诊断结果都是字典，字段形状不完全固定时用 Any 更合适


class DeviceDiagnosticService:  # 定义设备诊断服务类；AgentRuntime 会创建这个类的实例，把诊断能力包装成一个工具
    """根据用户问题和业务报表生成扫地机器人设备初步诊断。"""

    ISSUE_NAMES = {  # 定义诊断类型对应的中文名称，最终会返回给模型和前端工具轨迹
        "cleaning_coverage_degraded": "清洁覆盖异常",  # 覆盖率下降、漏扫区域增多时使用
        "navigation_obstacle_issue": "导航避障异常",  # 避障失败、跨楼层失败、卡住时使用
        "charging_battery_issue": "回充或电池异常",  # 自动回充成功率低、电池衰减明显时使用
        "consumable_maintenance_due": "耗材维护风险",  # 主刷、边刷、滤网、胶刷等接近更换阈值时使用
        "mopping_issue": "拖地效果异常",  # 水箱、拖地功能、地面材质相关问题时使用
        "pet_cleaning_issue": "宠物场景清洁异常",  # 毛发、猫砂、养宠家庭清洁问题时使用
        "general_device_check": "设备综合初筛",  # 没有命中明确分类时使用
    }  # 诊断类型名称映射结束

    ISSUE_KEYWORDS = {  # 定义每类问题对应的关键词；分类时会优先看用户问题，再看报表文本
        "cleaning_coverage_degraded": ("漏扫", "覆盖率", "清扫不干净", "清洁效率", "无死角", "沿边"),  # 清洁覆盖相关关键词
        "navigation_obstacle_issue": ("避障", "跨楼层", "卡住", "电线", "玩具", "失败"),  # 导航避障相关关键词
        "charging_battery_issue": ("回充", "充电", "基站", "电池", "自动回充", "衰减"),  # 回充和电池相关关键词
        "consumable_maintenance_due": ("主刷", "边刷", "滤网", "胶刷", "耗材", "尘盒", "集尘袋", "寿命", "磨损", "更换"),  # 耗材维护相关关键词
        "mopping_issue": ("拖地", "水箱", "湿拖", "大理石", "瓷砖", "加水"),  # 拖地相关关键词
        "pet_cleaning_issue": ("宠物", "毛发", "猫砂", "养宠", "猫", "狗"),  # 宠物场景相关关键词
    }  # 问题关键词配置结束

    EVIDENCE_KEYWORDS = {  # 定义每类问题从报表里应该优先抓取哪些证据行
        "cleaning_coverage_degraded": ("覆盖率", "漏扫", "日均清扫", "沿边", "滤网", "主刷"),  # 清洁覆盖证据关键词；滤网和主刷会影响吸力，所以也纳入漏扫证据
        "navigation_obstacle_issue": ("避障", "跨楼层", "卡住", "电线", "玩具", "失败"),  # 导航避障证据关键词
        "charging_battery_issue": ("自动回充", "回充", "电池", "充电", "基站", "衰减"),  # 回充电池证据关键词
        "consumable_maintenance_due": ("主刷", "边刷", "滤网", "胶刷", "耗材", "尘盒", "集尘袋", "寿命", "磨损", "更换"),  # 耗材证据关键词
        "mopping_issue": ("拖地", "水箱", "湿拖", "大理石", "瓷砖", "加水"),  # 拖地证据关键词
        "pet_cleaning_issue": ("宠物", "毛发", "猫砂", "养宠", "猫", "狗"),  # 宠物场景证据关键词
        "general_device_check": ("覆盖率", "寿命", "衰减", "失败", "磨损", "更换"),  # 综合初筛时使用的通用证据关键词
    }  # 证据关键词配置结束

    def diagnose(self, query: str, report_result: dict[str, Any]) -> dict[str, Any]:  # 根据用户问题和业务报表生成诊断结果
        """
        生成设备初步诊断结果。

        AgentRuntime 调用设备诊断工具时，
        会把用户本轮问题和业务报表查询结果传进来。

        这个方法主要做几件事：
        1. 从 report_result 中取出报表记录。
        2. 把记录压成文本，方便规则匹配。
        3. 判断问题类型和严重程度。
        4. 提取证据、可能原因和建议动作。
        5. 返回结构化字典，作为 Agent 的工具观察。
        """

        record = report_result.get("record") or {}  # 读取业务报表里的 record；如果没有命中报表，就用空字典兜底
        record_text = self._record_to_text(record)  # 把报表行转换成多行文本，后续分类、提取证据和判断严重程度都会复用
        issue_type = self._classify_issue(query=query, record_text=record_text)  # 根据用户问题和报表文本判断最可能的问题类型
        evidence = self._collect_evidence(issue_type=issue_type, record=record)  # 从报表里抽取能支撑诊断的证据行
        severity = self._estimate_severity(issue_type=issue_type, record_text=record_text, evidence=evidence)  # 根据数字阈值和风险词判断低中高
        likely_causes = self._likely_causes(issue_type=issue_type, severity=severity)  # 根据问题类型给出可能原因
        recommended_actions = self._recommended_actions(issue_type=issue_type, severity=severity)  # 根据问题类型给出处理动作
        return {  # 返回结构化诊断结果，AgentRuntime 会把它写入工具轨迹
            "issue_type": issue_type,  # 内部诊断类型，方便后续扩展统计或前端展示
            "issue_name": self.ISSUE_NAMES.get(issue_type, self.ISSUE_NAMES["general_device_check"]),  # 中文诊断名称，给最终回答使用
            "severity": severity,  # 严重程度，取值 low、medium 或 high
            "evidence": evidence,  # 诊断证据列表，说明结论来自哪些报表字段
            "likely_causes": likely_causes,  # 可能原因列表，用于最终回答解释“为什么”
            "recommended_actions": recommended_actions,  # 建议动作列表，用于最终回答告诉用户下一步怎么做
            "record_summary": self._record_summary(report_result=report_result, record=record),  # 报表摘要，保留月份和关键字段
        }  # 诊断结果字典结束

    def _record_to_text(self, record: dict[str, Any]) -> str:  # 把一条业务报表记录转换成文本
        """
        将报表记录转换为规则匹配用的文本。

        CSV 读出来的报表记录是字典，
        而规则匹配更适合在一段文本里查关键词和数字。

        这个方法主要做几件事：
        1. 遍历报表字段和值。
        2. 跳过空值。
        3. 拼成“字段: 值”的多行文本。
        4. 返回给分类和严重程度判断使用。
        """

        lines: list[str] = []  # 初始化文本行列表
        for key, value in record.items():  # 遍历报表字段和值
            if not value:  # 跳过空字段，避免拼出没有意义的空行
                continue  # 继续处理下一项字段
            normalized_value = self._normalize_metric_text(value)  # 把字面量 \n 转成真实换行，保证 CSV 和手工数据都能统一处理
            lines.append(f"{key}: {normalized_value}")  # 拼出“字段: 值”的文本行
        return "\n".join(lines)  # 把所有字段行拼成一段文本

    def _normalize_metric_text(self, raw_value: Any) -> str:  # 规范化报表指标文本
        """
        规范化报表指标文本。

        示例 CSV 里有些单元格保存的是字面量 \\n，
        而手工构造测试数据可能是真实换行。

        这个方法主要做几件事：
        1. 把任意值转成字符串。
        2. 将字面量 \\n 替换成真实换行。
        3. 返回统一格式文本。
        4. 供证据提取和规则匹配复用。
        """

        return str(raw_value).replace("\\n", "\n")  # 把两个字符组成的 `\n` 替换成真正换行

    def _classify_issue(self, query: str, record_text: str) -> str:  # 判断用户问题最接近哪类设备问题
        """
        判断诊断问题类型。

        用户问题比报表数据更能表达“这次想诊断什么”，
        所以先匹配用户问题，再用报表文本做兜底。

        这个方法主要做几件事：
        1. 优先在用户问题里匹配各类关键词。
        2. 如果问题没有明显关键词，再匹配报表文本。
        3. 命中后返回内部 issue_type。
        4. 都没有命中时返回综合初筛。
        """

        for issue_type, keywords in self.ISSUE_KEYWORDS.items():  # 遍历每类问题和对应关键词
            if any(keyword in query for keyword in keywords):  # 只要用户问题命中任意关键词，就认定为该类问题
                return issue_type  # 返回命中的问题类型
        for issue_type, keywords in self.ISSUE_KEYWORDS.items():  # 如果用户问题不明显，再用报表内容兜底判断
            if any(keyword in record_text for keyword in keywords):  # 检查报表文本是否包含某类问题关键词
                return issue_type  # 返回命中的问题类型
        return "general_device_check"  # 没有命中任何明确类型时返回综合初筛

    def _collect_evidence(self, issue_type: str, record: dict[str, Any]) -> list[str]:  # 从报表记录里提取诊断证据
        """
        提取支撑诊断结论的报表证据。

        诊断工具需要可解释，
        所以不能只返回结论，还要返回结论依据。

        这个方法主要做几件事：
        1. 根据 issue_type 选择证据关键词。
        2. 遍历报表中的多行字段。
        3. 把命中关键词的行加入 evidence。
        4. 没有命中时返回兜底说明。
        """

        keywords = self.EVIDENCE_KEYWORDS.get(issue_type, self.EVIDENCE_KEYWORDS["general_device_check"])  # 取当前问题类型对应的证据关键词
        evidence: list[str] = []  # 初始化证据列表
        for field_name, raw_value in record.items():  # 遍历报表字段和值
            if not raw_value:  # 跳过空字段，避免产生没有意义的证据
                continue  # 继续处理下一项字段
            normalized_value = self._normalize_metric_text(raw_value)  # 先统一换行格式，兼容真实换行和字面量 \n
            for line in normalized_value.splitlines():  # 把字段值按换行拆开，因为 CSV 里一个单元格可能包含多条指标
                text = f"{field_name}: {line}".strip()  # 给证据行补上字段名，最终回答更容易说明来源
                if any(keyword in text for keyword in keywords) and text not in evidence:  # 命中证据关键词且还没收集过时加入列表
                    evidence.append(text)  # 追加一条证据
        if evidence:  # 如果已经提取到证据，就直接返回
            return evidence[:6]  # 最多返回 6 条证据，避免工具观察过长
        return ["当前报表未命中明显异常字段，需要结合用户描述继续排查。"]  # 没有证据时返回兜底说明

    def _estimate_severity(self, issue_type: str, record_text: str, evidence: list[str]) -> str:  # 根据报表数字和风险词判断严重程度
        """
        判断诊断严重程度。

        严重程度来自确定性规则，
        主要看覆盖率、失败次数、寿命百分比、电池衰减和风险词。

        这个方法主要做几件事：
        1. 先检查高风险词，例如严重、紧急、急需。
        2. 再检查覆盖率、成功率、失败次数等数字阈值。
        3. 最后检查中风险词和普通异常证据。
        4. 返回 high、medium 或 low。
        """

        combined_text = f"{record_text}\n" + "\n".join(evidence)  # 把报表全文和证据拼在一起，方便统一判断
        if any(word in combined_text for word in ("严重", "紧急", "急需", "严重++", "严重+")):  # 高风险词直接判高
            return "high"  # 返回高风险
        coverage = self._extract_percent(label="覆盖率", text=combined_text)  # 提取覆盖率百分比
        auto_charge = self._extract_percent(label="自动回充成功率", text=combined_text)  # 提取自动回充成功率
        battery_decay = self._extract_percent(label="电池衰减", text=combined_text)  # 提取电池衰减比例
        low_life_percent = self._extract_min_percent_after_keywords(text=combined_text, keywords=("滤网", "HEPA滤网", "主刷", "边刷", "胶刷", "寿命"))  # 提取耗材附近最小百分比
        failure_count = self._extract_max_count(text=combined_text, suffixes=("次/周", "次/天", "次/月"))  # 提取失败或异常次数
        if coverage is not None and coverage < 85:  # 覆盖率低于 85% 认为已经明显异常
            return "high"  # 返回高风险
        if auto_charge is not None and auto_charge < 90:  # 自动回充成功率低于 90% 认为较严重
            return "high"  # 返回高风险
        if battery_decay is not None and battery_decay >= 30:  # 电池衰减达到 30% 认为高风险
            return "high"  # 返回高风险
        if low_life_percent is not None and low_life_percent <= 15:  # 耗材寿命低于等于 15% 认为需要尽快维护
            return "high"  # 返回高风险
        if failure_count is not None and failure_count >= 4:  # 失败次数每周期达到 4 次及以上认为高风险
            return "high"  # 返回高风险
        if any(word in combined_text for word in ("中度", "待更换", "剩余20%", "剩余25%", "剩余30%")):  # 中风险词或接近维护阈值时判中
            return "medium"  # 返回中风险
        if coverage is not None and coverage < 90:  # 覆盖率低于 90% 但未低到 85%，判中
            return "medium"  # 返回中风险
        if auto_charge is not None and auto_charge < 95:  # 自动回充成功率低于 95% 但不低于 90%，判中
            return "medium"  # 返回中风险
        if battery_decay is not None and battery_decay >= 20:  # 电池衰减达到 20% 判中
            return "medium"  # 返回中风险
        if low_life_percent is not None and low_life_percent <= 30:  # 耗材寿命低于等于 30% 判中
            return "medium"  # 返回中风险
        if failure_count is not None and failure_count >= 2:  # 失败次数每周期达到 2 次判中
            return "medium"  # 返回中风险
        if issue_type != "general_device_check" and evidence:  # 命中明确问题类型且有证据，最低也给 low
            return "low"  # 返回低风险
        return "low"  # 默认低风险

    def _extract_percent(self, label: str, text: str) -> int | None:  # 从指定标签后提取百分比
        """
        从文本中提取某个指标的百分比。

        报表里常见格式类似“覆盖率:90%”或“电池衰减:30%”，
        这个方法负责把其中的数字提出来。

        这个方法主要做几件事：
        1. 根据指标名称构造正则。
        2. 查找指标后面的百分比数字。
        3. 命中时转成 int。
        4. 未命中时返回 None。
        """

        match = re.search(rf"{re.escape(label)}[^0-9]{{0,12}}(\d+)%", text)  # 在 label 后面有限范围内寻找百分比数字
        if not match:  # 没有找到对应指标时返回空
            return None  # 返回 None 表示没有该指标
        return int(match.group(1))  # 把第一个捕获组转成整数

    def _extract_min_percent_after_keywords(self, text: str, keywords: tuple[str, ...]) -> int | None:  # 提取耗材关键词附近最小百分比
        """
        提取耗材相关的最小百分比。

        耗材状态可能写成“HEPA滤网:剩余10%”，
        也可能写成“滤网寿命:剩余50天”。

        这个方法主要做几件事：
        1. 遍历耗材关键词。
        2. 在关键词附近寻找百分比。
        3. 收集所有命中的百分比。
        4. 返回最小值作为最紧张的耗材寿命。
        """

        values: list[int] = []  # 初始化百分比列表
        for keyword in keywords:  # 遍历主刷、边刷、滤网等关键词
            for match in re.finditer(rf"{re.escape(keyword)}[^0-9]{{0,16}}(\d+)%", text):  # 查找关键词附近的百分比
                values.append(int(match.group(1)))  # 追加命中的百分比数字
        if not values:  # 没有找到任何耗材百分比时返回空
            return None  # 返回 None 表示没有可用寿命百分比
        return min(values)  # 返回最小百分比

    def _extract_max_count(self, text: str, suffixes: tuple[str, ...]) -> int | None:  # 提取最大异常次数
        """
        提取文本中的最大次数。

        报表中失败指标常见格式是“3次/周”或“2次/天”，
        这个方法把这些数字取出来用于风险判断。

        这个方法主要做几件事：
        1. 遍历次数单位后缀。
        2. 查找后缀前面的数字。
        3. 收集所有次数。
        4. 返回最大次数。
        """

        values: list[int] = []  # 初始化次数列表
        for suffix in suffixes:  # 遍历次/周、次/天、次/月等单位
            for match in re.finditer(rf"(\d+){re.escape(suffix)}", text):  # 查找形如“3次/周”的数字
                values.append(int(match.group(1)))  # 追加次数数字
        if not values:  # 没有次数指标时返回空
            return None  # 返回 None 表示没有次数数据
        return max(values)  # 返回最大次数

    def _likely_causes(self, issue_type: str, severity: str) -> list[str]:  # 根据问题类型返回可能原因
        """
        生成可能原因列表。

        这里用固定规则模板，
        保证诊断解释稳定、可控、可复现。

        这个方法主要做几件事：
        1. 根据 issue_type 选择原因模板。
        2. 对高风险问题追加“需要进一步检测”的原因。
        3. 返回原因列表。
        4. 供最终回答组织自然语言。
        """

        causes_map = {  # 定义每类问题的可能原因模板
            "cleaning_coverage_degraded": ["低矮家具或复杂角落限制机器进入。", "地图分区、禁区或清扫路线可能需要重新校准。", "滤网或主刷状态下降导致吸力和覆盖效果变差。"],  # 清洁覆盖异常原因
            "navigation_obstacle_issue": ["地面电线、玩具或门槛增加了避障难度。", "传感器表面可能有灰尘，影响识别效果。", "跨楼层或复杂户型需要重新建图或分区。"],  # 导航避障异常原因
            "charging_battery_issue": ["基站周围可能有障碍物或摆放位置不稳定。", "电池衰减会降低回充前的剩余续航。", "充电触点或底部传感器可能需要清洁。"],  # 回充电池异常原因
            "consumable_maintenance_due": ["滤网、主刷或边刷接近维护阈值。", "毛发缠绕会增加滚刷阻力并降低吸力。", "尘盒或集尘袋状态会影响整体清洁效率。"],  # 耗材维护风险原因
            "mopping_issue": ["水箱使用率或加水频率可能不稳定。", "大理石、瓷砖等地面材质对水量和拖布状态更敏感。", "拖地功能设置可能没有覆盖主要清洁区域。"],  # 拖地异常原因
            "pet_cleaning_issue": ["宠物毛发会提高胶刷缠绕和滤网负担。", "猫砂颗粒容易影响滚刷、尘盒和局部清洁效果。", "养宠场景通常需要更高频的尘盒和滤网维护。"],  # 宠物场景异常原因
            "general_device_check": ["当前问题未命中单一故障类型，需要结合报表和用户描述综合排查。", "设备状态可能同时受到环境、耗材和设置影响。"],  # 综合初筛原因
        }  # 可能原因模板结束
        causes = list(causes_map.get(issue_type, causes_map["general_device_check"]))  # 复制一份原因列表，避免修改类内模板
        if severity == "high":  # 高风险时追加更明确的排查提示
            causes.append("异常程度较高，可能已经影响连续清扫或设备闭环能力。")  # 追加高风险原因
        return causes  # 返回可能原因列表

    def _recommended_actions(self, issue_type: str, severity: str) -> list[str]:  # 根据问题类型返回建议动作
        """
        生成建议处理动作。

        建议动作保持客服场景可执行，
        优先给用户自查和维护步骤，高风险再提示售后检测。

        这个方法主要做几件事：
        1. 根据 issue_type 选择动作模板。
        2. 对高风险问题追加售后检测建议。
        3. 返回动作列表。
        4. 供 Agent 最终回答整合。
        """

        actions_map = {  # 定义每类问题的建议动作模板
            "cleaning_coverage_degraded": ["先清理滤网、主刷和边刷，排除吸力下降。", "检查沙发底部、床底和阳台角落是否有高度或障碍限制。", "重新建图或调整清扫分区，观察下一次覆盖率是否恢复。"],  # 清洁覆盖异常建议
            "navigation_obstacle_issue": ["整理地面电线、拖鞋和玩具，减少避障干扰。", "擦拭避障传感器和机身前部识别区域。", "复杂户型建议分区清扫或重新建图。"],  # 导航避障异常建议
            "charging_battery_issue": ["清理基站周围 0.5 米范围内障碍物。", "擦拭机器充电触点和基站触点。", "观察电池衰减和自动回充成功率是否持续恶化。"],  # 回充电池异常建议
            "consumable_maintenance_due": ["清理主刷、边刷和胶刷缠绕物。", "清洗或更换滤网，维护后再观察吸力和覆盖率。", "检查尘盒或集尘袋是否需要清理。"],  # 耗材维护风险建议
            "mopping_issue": ["检查水箱是否安装到位并保持足够水量。", "清洗拖布并根据地面材质调整水量档位。", "对大理石或瓷砖区域单独设置拖地分区。"],  # 拖地异常建议
            "pet_cleaning_issue": ["提高养宠区域清扫频率。", "优先清理胶刷和尘盒里的毛发。", "缩短滤网维护周期，避免毛发和粉尘降低吸力。"],  # 宠物场景异常建议
            "general_device_check": ["先完成滤网、主刷、边刷、传感器和基站触点的基础检查。", "结合下一次清扫结果再判断是否需要进一步售后排查。"],  # 综合初筛建议
        }  # 建议动作模板结束
        actions = list(actions_map.get(issue_type, actions_map["general_device_check"]))  # 复制动作列表，避免修改模板本身
        if severity == "high":  # 高风险时追加售后建议
            actions.append("如果完成上述步骤后仍连续异常，建议创建售后工单或预约检测。")  # 追加高风险动作
        return actions  # 返回建议动作列表

    def _record_summary(self, report_result: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:  # 生成报表摘要
        """
        生成诊断所用报表的摘要。

        原始 CSV 记录字段较多，
        工具观察里只需要保留本次诊断最关键的信息。

        这个方法主要做几件事：
        1. 保留报表是否命中。
        2. 保留使用的月份。
        3. 保留是否使用最新月份兜底。
        4. 保留核心报表字段。
        """

        return {  # 返回压缩后的报表摘要
            "found": bool(report_result.get("found")),  # 说明是否找到可用报表
            "month": report_result.get("month"),  # 本次诊断使用的月份
            "fallback_used": bool(report_result.get("fallback_used")),  # 是否使用了最新月份兜底
            "fallback_reason": report_result.get("fallback_reason"),  # 兜底原因，方便调试工具轨迹
            "feature": record.get("特征"),  # 用户场景特征，例如户型、宠物、地面材质
            "cleaning_efficiency": record.get("清洁效率"),  # 清洁效率相关指标
            "consumables": record.get("耗材"),  # 耗材状态指标
            "comparison": record.get("对比"),  # 同类用户对比信息
        }  # 报表摘要字典结束

"""One checklist catalogue for the online editor, workbook and submission service."""

import json
from pathlib import Path


def _check(key, group, label, text, *, timing=""):
    return dict(key=key, group=group, label=label, text=text, kind="check",
                tag="", timing=timing)


def _catalog():
    # Only the transcribed printed standard is shipped. No completed forms or scans.
    js = json.loads(Path(__file__).with_name("jiangsu.json").read_text(encoding="utf-8"))
    archive = [
        dict(key=str(r["id"]), group=js["groups"][r["group"]]["title"],
             label=r["title"], text=r["text"], tag=r["tag"], kind=r["kind"],
             unit=r["unit"], value=r["value"], reasons=r["reasons"])
        for r in js["rules"]
    ]
    blood = [
        _check("indication", "输血前", "指征与依据", "逐次核对输血指征、评估依据和适用审批。合理性疑问单独说明。"),
        _check("consent", "输血前", "知情同意与医嘱", "核对知情同意、申请与医嘱是否齐全、一致。"),
        _check("test", "输血前", "输血前检查", "核实适用的病原体检测、血型和配血报告，特殊情况注明依据。"),
        _check("verify", "输血过程", "交接与床旁核对", "分别核对发血环节、交接签名、床旁双人核对和记录留存。"),
        _check("product", "输血过程", "输注信息", "按治疗例次核对记录单中的血液成分、血型、剂量、单位及输注时间。"),
        _check("course", "输血过程", "当日观察与一致性", "对照输血记录单、病程和护理记录，术中输血加核手术及麻醉记录。"),
        _check("reaction", "输血过程", "输血反应与处理", "核对反应观察。有反应时核对处置与反馈，发生反应本身不计为缺陷。"),
        _check("time", "输血后", "24 小时内综合评价", "从治疗结束到医师记录综合评价，按实际时刻核查。依据《临床用血技术规范（2025年版）》第 42 条。", timing="blood"),
        _check("effect", "输血后", "综合评价内容", "核对成分与剂量、输注经过、反应及其处理、疗效评价等。"),
    ]
    implant = [
        _check("applicable", "使用前", "使用范围与依据", "仅核查实际使用的植入性高值耗材。对照院内目录和使用登记，核实使用依据。"),
        _check("discussion", "使用前", "术前讨论", "核查使用的必要性、可行性和经济性。"),
        _check("consent", "使用前", "知情同意", "按适用规定核对知情同意、签署及产品名称、规格、型号、生产企业和金额。"),
        _check("change", "使用前", "变更手续", "未变更选不适用。发生变更时核实原因、告知和相应确认记录。"),
        _check("product", "使用与追溯", "产品信息", "按实际植入品种核查使用日期、手术或操作、名称、规格、型号与数量。"),
        _check("match", "使用与追溯", "三处记录一致", "核对知情同意书、手术操作记录和使用登记单。差异注明哪份记录、哪一种材料。"),
        _check("barcode", "使用与追溯", "条形码追溯", "逐件核实病历与使用登记中的条码齐全、关联正确。"),
        _check("review", "使用与追溯", "合理性复核", "涉及合理性争议时记录专业复核意见及依据，无争议时选不适用。"),
    ]
    surgery = [
        _check("auth", "手术信息", "手术等级与授权", "核实手术日期、名称、三级或四级、实际术者及对应的手术权限。"),
        _check("external", "手术信息", "外请与审批", "按适用条件核对外请会诊单、会诊记录和审批。无外请时选不适用。"),
        _check("mdt", "手术信息", "四级手术多学科讨论", "四级手术逐例查术前多学科讨论记录。紧急抢救等情形单列依据，交人工复核。"),
    ]
    for number in (36, 37, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 67):
        rule = archive[number - 1]
        surgery.append(_check(str(number), "手术相关条款", rule["label"],
                              f"核查江苏省表第 {number} 条与本次手术有关的内容。缺陷情形包括" + rule["text"]))
    surgery.append(_check("site", "手术相关条款", "手术部位标示", "核对部位标示和相应记录，注明特殊情形。"))
    critical = [
        _check("source", "报告与接收", "项目与来源", "逐项核对报告标识、来源部门、结果及发送与接收记录。"),
        _check("report", "报告与接收", "出现至临床获取", "核对出现和临床接获时间，按适用专业与院内制度判定。", timing="report"),
        _check("readback", "报告与接收", "复读确认与通知", "核对接收确认、复读、通知相关医师的时间及记录。"),
        _check("action", "处置与记录", "医师处置", "核对处置时间、措施或判断依据及后续结果。紧急情况应即时按院内制度处置。"),
        _check("register", "处置与记录", "专项登记", "核查院内危急值登记是否完整。登记与病程记录分别判定。"),
        _check("course", "处置与记录", "出现当日病程记录", "核实出现当日的处置记录和所在位置。跨日记录保留具体时间，缺记录不直接推断临床未处置。", timing="course"),
    ]
    running = [
        _check("asof", "检查时点", "截至时间与进度", "按检查时点核实入院、转科及当前阶段。无关环节选不适用，未到期事项注明复查安排。"),
        _check("first", "检查时点", "入院记录及首次病程", "仅核查已到期环节的完成情况、内容和签名。"),
        _check("round", "在院经过", "查房及病情变化", "对照查房时点、病情评估与变化后的分析、处理意见和结果。"),
        _check("order", "在院经过", "医嘱与检验检查", "核查重要医嘱的开立、调整依据以及报告是否已返回。"),
        _check("report", "在院经过", "结果分析与处理", "区分尚未回报与报告返回后缺分析记录。按实际时间核查相关病程和后续安排。", timing="running"),
        _check("follow", "在院经过", "后续复查安排", "按任务要求登记尚待追踪的环节及复查时点，没有后续事项选不适用。"),
    ]
    # No approved local score tables supplied for these two projects.
    def local(topic):
        return [
            _check("basis", "院内专项", "适用依据与检查范围", f"核对本次任务指定的{topic}文件、版本、适用对象及要求。未取得依据请暂存待核。"),
            _check("items", "院内专项", "逐项核对执行情况", "根据本期下发的检查表逐项核实，注明已核对的条目范围及证据位置。"),
            _check("detail", "院内专项", "异常与跟踪", "按本期要求记录问题条号、事实和复核依据。无相关情形时选不适用。"),
        ]

    templates = {
        "blood": ("输血病历", blood),
        "implant": ("植入性高值耗材", implant),
        "surgery": ("三级及以上手术", surgery),
        "archive": ("归档病历", archive),
        "running": ("运行病历", running),
        "critical": ("住院危急值", critical),
        "vte": ("VTE 病历", local("VTE")),
        "path": ("临床路径病历", local("临床路径")),
    }
    return {
        key: dict(title=title, fields=fields, basis=js["name"] if key == "archive" else "")
        for key, (title, fields) in templates.items()
    }


_FORMS = _catalog()


def catalog():
    """Shared read-only definitions. No patient or reviewer data here."""
    return _FORMS


# The collaboration portal and earlier workbench tasks still use the original
# six fields in _FORMS. Only new medical-office tasks opt into this version.
_RUNNING_CHOICES = {"pass": "符合", "fail": "缺陷", "due": "未到期", "na": "不适用", "pending": "待核"}
_TIME_CHOICES = {"pass": "符合", "late": "超时完成", "missing": "逾期未见", "fail": "其他异常",
                 "due": "未到期", "na": "不适用", "pending": "待核"}
_FINDINGS = {"fail", "late", "missing"}


def _deadline(key, group, label, text, source, *refs):
    return dict(key=key, group=group, label=label, text=text, source=source, tag="",
                kind="deadline", refs=list(refs), choices=_TIME_CHOICES)


# References are navigation and manual linking options, never automatic scores.
_DEADLINES = [
    _deadline("t01", "入院与查房", "首次病程",
              "入院后 8 小时内完成。另核病例特点、拟诊讨论、诊疗计划及审签。",
              "病历书写基本规范第 22 条（一）", "7", "29", "30"),
    _deadline("t02", "入院与查房", "入院记录",
              "入院及再次入院记录在入院后 24 小时内完成。短时住院另核离院与死亡记录。",
              "病历书写基本规范第 17 条", "7", "6"),
    _deadline("t03", "入院与查房", "首次查房记录",
              "入院后 48 小时内核主治医师首次查房记录。对照省表再核重点检查、分析与审签。第 8 条不重复记。",
              "病历书写基本规范第 22 条（三）、省表第 31 条", "31"),
    _deadline("t04", "入院与查房", "日常病程",
              "按病情分段核对。病危随变化及时记录，每天至少一次，精确到分钟。病重至少每两天一次，稳定至少每三天一次。",
              "病历书写基本规范第 22 条（二）", "8", "35"),
    _deadline("t05", "入院与查房", "各级查房",
              "工作日每天至少两次，非工作日每天至少一次。每周最高级别医师至少两次、中间级别至少三次。分别核查房行为和记录。",
              "医疗质量安全核心制度要点第二项", "33", "32"),
    _deadline("t06", "入院与查房", "初评与再评",
              "新入院、转科核初评。手术、危重病情变化、非计划再手术、疗效不佳等核再评及医师资质。具体时限按适用制度。",
              "省表第 34、35 条", "34", "35"),
    _deadline("t07", "入院与查房", "上级审签",
              "核应签、实签与记录完成先后，区分未签、迟签和暂时无法核实。具体审签时限按适用院规。",
              "省表第 11、29、31 条", "11", "29", "31"),
    _deadline("t08", "住院期间", "经治医师变更",
              "交班记录在交班前完成，接班记录在接班后 24 小时内完成。",
              "病历书写基本规范第 22 条（五）", "44", "8"),
    _deadline("t09", "住院期间", "转科",
              "转出前完成转出记录，紧急转出另核依据。转入后 24 小时内完成转入记录。",
              "病历书写基本规范第 22 条（六）", "44", "8"),
    _deadline("t10", "住院期间", "长住院阶段小结",
              "按月核对。交接班或转科记录可替代相应阶段小结，须核实对应期间和内容。",
              "病历书写基本规范第 22 条（七）", "44"),
    _deadline("t11", "住院期间", "超过 30 天的科室大查房",
              "另核科室大查房记录及评价分析。合并记录应核标题与内容，不能仅以阶段小结代替。",
              "省表第 45 条", "45"),
    _deadline("t12", "住院期间", "重要检验检查",
              "逐项串联医嘱、取材、报告、病程分析、处理及复查。区分未回报与已回报缺后续，时限按项目及院规核对。",
              "病历书写基本规范第 22 条、省表第 36 条", "36", "9", "10", "78"),
    _deadline("t13", "住院期间", "康复治疗和评定",
              "按病种、阶段和介入条件核对康复介入和功能评定。具体评定时限查适用院规，避免套用其他病种的介入指标。",
              "康复医学专业医疗质量控制指标（2022 年版）第五至七项", "34", "41"),
    _deadline("t14", "抢救与诊疗", "危重抢救",
              "抢救结束后 6 小时内记入病历。核到分钟及主持者审核签字。因抢救未能及时书写的，另查补记时间和补记人。",
              "医疗质量安全核心制度要点第七项、江苏省医疗纠纷预防与处理条例第 14 条", "43", "8"),
    _deadline("t15", "抢救与诊疗", "有创诊疗操作",
              "操作结束即刻书写，核操作者签名。",
              "病历书写基本规范第 22 条（九）", "47", "8"),
    _deadline("t16", "抢救与诊疗", "院内急会诊",
              "请求发出后 10 分钟内到位，结束后即刻完成记录。另核意见落实。",
              "医疗质量安全核心制度要点第三项、病历书写基本规范第 22 条（十）", "38", "8"),
    _deadline("t17", "抢救与诊疗", "院内普通会诊",
              "请求发出后 24 小时内完成。监测以会诊医师电子签章为完成点。常规意见记录的 48 小时要求不延长会诊完成时限。",
              "医疗质量安全核心制度要点第三项及 2025 年监测指标 7、病历书写基本规范第 22 条（十）", "38", "8"),
    _deadline("t18", "抢救与诊疗", "危急值",
              "核出现、临床获取、复读确认、立即通知医师、处置及出现当日病程。缺记录时另核实际处置，按项目及院规判断时限。",
              "医疗质量安全核心制度要点第十四项及 2025 年监测指标 31、32", "35", "36"),
    _deadline("t19", "抢救与诊疗", "输血",
              "逐次核知情同意、当日观察、反应及处理。输血治疗结束后 24 小时内核医师综合评价记录。",
              "临床用血技术规范（2025 年版）第 42 条、病历书写基本规范第 25 条", "42"),
    _deadline("t20", "手术与知情", "术前讨论和知情",
              "除以紧急抢救生命为目的的急诊手术等适用例外，先完成讨论再开手术医嘱、签手术同意书。四级手术另核多学科讨论。",
              "医疗质量安全核心制度要点第八项、2026 年国家医疗质量安全改进目标七", "50", "48", "49", "64"),
    _deadline("t21", "手术与知情", "术者术前查看",
              "查术前 24 小时内术者查看记录，并核审批与术前小结。",
              "省表第 51 条、医疗质量安全核心制度要点第二项", "51"),
    _deadline("t22", "手术与知情", "手术文书",
              "术后首次病程即时完成，手术记录在术后 24 小时内完成，两份文书分别核对。",
              "病历书写基本规范第 22 条（十五）（十八）", "7", "8", "53", "54"),
    _deadline("t23", "手术与知情", "术后查房与病程",
              "核术者术后 24 小时内查房、上级医师术后 3 天内查房及术后连续 3 天病程。逐日核查，未到期不判缺失。",
              "医疗质量安全核心制度要点第二项、省表第 57 条", "57"),
    _deadline("t24", "手术与知情", "特殊检查、麻醉、治疗",
              "查实施前的告知签署及麻醉术前术后访视记录。术中扩大范围或改变方式，核实是否已事先告知。",
              "病历书写基本规范第 23 至 26 条、省表第 50、64 至 67 条", "64", "65", "66", "67", "50"),
    _deadline("t25", "报告与离院", "传染病报告",
              "甲类、按甲类管理及新发、突发原因不明、暴发流行等规定情形自发现起 2 小时内网络报告。"
              "其余乙、丙类按规定报告对象核诊断后 24 小时。按当时有效分类分别查报告动作和病历记录。",
              "传染病防治法第 45 条、传染病信息报告管理规范（2026 年版）", "61"),
    _deadline("t26", "报告与离院", "离院与死亡",
              "在院时不提前判缺。出院或死亡记录自出院或死亡起 24 小时内完成，24 小时内入出院或入院死亡的相应记录也从出院或死亡起算。",
              "病历书写基本规范第 17 条、第 22 条（二十）（二十一）", "7", "73", "74", "75"),
    _deadline("t27", "报告与离院", "死亡病例讨论",
              "原则上在死亡后一周内完成。尸检病例在尸检报告出具后一周内再讨论。",
              "医疗质量安全核心制度要点第九项、病历书写基本规范第 22 条（二十二）", "63", "49"),
]
_RUNNING_FORM = dict(
    title="运行病历", basis=_FORMS["archive"]["basis"] + " · 运行检查与时限核查",
    running80=True,
    fields=[dict(f, choices=_RUNNING_CHOICES) for f in _FORMS["archive"]["fields"]] + _DEADLINES,
)


def running_form():
    """Workstation-only running chart, with the same rule IDs as the archive."""
    return _RUNNING_FORM


def validate_running(answers, *, final):
    """Only confirmed province rules contribute points. No terminal grade."""
    return _validate(_RUNNING_FORM["fields"], answers, final=final, grade_archive=False)


def validate(kind, answers, *, final):
    """Recompute all findings and grading on the server, including Excel imports."""
    if not isinstance(kind, str) or kind not in _FORMS:
        raise ValueError("检查表或填写结果格式有误")
    return _validate(_FORMS[kind]["fields"], answers, final=final, grade_archive=kind == "archive")


def _validate(fields, answers, *, final, grade_archive):
    if not isinstance(answers, dict):
        raise ValueError("检查表或填写结果格式有误")
    if answers.keys() - {f["key"] for f in fields}:
        raise ValueError("有不属于当前检查表的条目，请核对表单版本")
    clean, issues, heavy = {}, {}, []
    deduction = 0
    complete = True
    for field in fields:
        key = field["key"]
        title = f"第 {key} 条 " + field["label"] if key.isdigit() else field["label"]
        raw = answers.get(key, {})
        mode = field["kind"]
        allowed = {"status", "note", "link" if mode == "deadline" else "count"}
        if not isinstance(raw, dict) or raw.keys() - allowed:
            raise ValueError(title + "填写格式有误")
        status = raw.get("status", "pending")
        if not isinstance(status, str) or status not in field.get("choices", ("pass", "na", "fail", "pending")):
            raise ValueError(title + "检查结论无效")
        note = raw.get("note", "")
        if not isinstance(note, str) or len(note) > 500 or any(
            (ord(c) < 32 and c not in "\r\n\t") or 0xD800 <= ord(c) <= 0xDFFF
            or c in "\ufffe\uffff" for c in note
        ):
            raise ValueError(title + "说明须为 500 字内的有效文本")
        note = note.strip()
        if status == "pending":
            if final:
                raise ValueError(title + "尚未核完，请逐项确认后提交")
            complete = False
        limit = 999 if mode == "count" else 5 if mode == "judge" else 1
        count = raw.get("count", 1)
        if type(count) is not int or not 1 <= count <= limit or (status != "fail" and count != 1):
            raise ValueError(title + "数量或分值有误")
        item = dict(status=status, note=note)
        if status in _FINDINGS and not note:
            complete = False
            if final:
                raise ValueError(title + "请填写缺陷事实或依据")
        if mode == "deadline":
            # Rules precede the time checks. Attach a finding only to an explicitly
            # linked, confirmed defect, never to the first suggested rule by default.
            finding = f"时限 · {title} · {field['choices'][status]} · {note}"
            if "link" in raw:
                link = raw["link"]
                if (status not in _FINDINGS or link not in field["refs"]
                        or link not in issues or not clean[link]["note"]):
                    raise ValueError(title + "只能关联对应条款中已确认的缺陷")
                item["link"] = link
                issues[link] += "；" + finding
            elif status in _FINDINGS:
                issues[key] = finding
        elif status == "fail":
            if mode == "heavy":
                heavy.append(int(key))
            elif mode == "judge":
                if "count" not in raw:
                    complete = False
                    if final:
                        raise ValueError("第 80 条须人工选择 1 至 5 分并说明理由")
                else:
                    item["count"] = count
                    deduction += count
            elif mode == "count":
                item["count"] = count
                deduction += field["value"] * count
            elif mode == "fixed":
                deduction += field["value"]
            issues[key] = title + " · " + note
        if key in answers:
            clean[key] = item
    if not any(a["status"] == "pass" or a["status"] in _FINDINGS for a in clean.values()):
        complete = False
        if final:
            if any(a["status"] == "due" for a in clean.values()):
                raise ValueError("全部未到期或不适用，请核实本次检查范围")
            raise ValueError("全部不适用，请先核实本份病历是否应纳入任务")
    grade = ""
    if final and grade_archive:
        grade = "丙" if heavy or deduction >= 31 else "乙" if deduction >= 16 else "甲"
    return dict(answers=clean, issues=list(issues.values()), grade=grade, deduction=deduction,
                heavy=heavy, complete=complete)

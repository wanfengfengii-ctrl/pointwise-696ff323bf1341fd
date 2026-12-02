"""附读发行的表单解析与可行安排求解。

一条路由（route）对应一个主印样入口：``(入口句编号, 同册附样印样号, 回位句编号)``，
句编号都是固定主印样 ``SealedPayload.sentences`` 里的稳定 ``Sentence.id``。

实物安排口径（见 RETURN-READING.md）：

* 每张附纸印一份完整附样，绑定一个附样号，至多带一个固定回位；
  同 ``(附样, 固定回位)`` 的入口共用同一张纸号。
* 每条回条只印一个回位；同一回位的回条号可在同轮不同入口、甚至不同附样间复用。
* 入口若没有回条，其回位必须由所领附纸的固定回位给出；
  入口若有回条，回位由该回条给出，附纸只负责完整附样内容（可与同册其他入口共纸）。

额度 ``papers``/``slips`` 是两种实物各自的上限。求解器对“哪些回位走回条”做
完备的子集搜索，找到的第一个规范安排即预览/签出所确认的安排；确无安排时抛
``Conflict``，调用方不得落库任何发行件。
"""

from dataclasses import asdict, dataclass
import json

from draft.sections import Conflict

MAX_ID = 2**63 - 1


def parse_id(value: str, label: str = '编号') -> int:
    """解析纸号/条号/句编号等正整数线格式；格式错误抛 ValueError（HTTP 400）。"""
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
        raise ValueError(f'{label}须为有效正整数')
    if len(value) > 19:
        raise ValueError(f'{label}超出允许范围')
    number = int(value)
    if not 0 < number <= MAX_ID:
        raise ValueError(f'{label}须为有效正整数')
    return number


def parse_quota(value: str, label: str) -> int:
    """解析当班额度（非负整数）。"""
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
        raise ValueError(f'{label}须为非负整数')
    if len(value) > 19:
        raise ValueError(f'{label}超出允许范围')
    number = int(value)
    if number > MAX_ID:
        raise ValueError(f'{label}超出允许范围')
    return number


@dataclass(frozen=True)
class Route:
    row: int          # 非空行序号（从 1 开始）
    entry: int        # 主印样入口句 Sentence.id
    aside: int        # 同册已签附样 edition 号
    ret: int          # 主印样回位句 Sentence.id


@dataclass(frozen=True)
class Paper:
    no: int                       # 发行内附纸号（从 1 开始）
    aside: int                    # 该纸完整印出的附样 edition 号
    fixed: int | None             # 纸上固定回位句 id；无固定回位为 None


@dataclass(frozen=True)
class Slip:
    no: int                       # 发行内回条号（从 1 开始）
    ret: int                      # 回条上印的唯一回位句 id


@dataclass(frozen=True)
class Assignment:
    row: int
    entry: int
    aside: int
    ret: int
    paper: int                    # 该入口实领附纸号
    slip: int | None              # 该入口实领回条号；只领附纸时为 None


@dataclass(frozen=True)
class Plan:
    main: int                     # 主印样 edition 号
    paper_quota: int
    slip_quota: int
    routes: tuple[Route, ...]
    papers: tuple[Paper, ...]
    slips: tuple[Slip, ...]
    assignments: tuple[Assignment, ...]

    def paper_by_no(self, number: int) -> Paper | None:
        return next((paper for paper in self.papers if paper.no == number), None)

    def slip_by_no(self, number: int) -> Slip | None:
        return next((slip for slip in self.slips if slip.no == number), None)

    def assignment_for_entry(self, entry: int) -> Assignment | None:
        return next((item for item in self.assignments if item.entry == entry), None)

    @property
    def paper_usage(self) -> int:
        return len(self.papers)

    @property
    def slip_usage(self) -> int:
        return len(self.slips)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(',', ':'))


def plan_from_dict(data: dict) -> Plan:
    return Plan(
        main=data['main'],
        paper_quota=data['paper_quota'],
        slip_quota=data['slip_quota'],
        routes=tuple(Route(**item) for item in data['routes']),
        papers=tuple(Paper(**item) for item in data['papers']),
        slips=tuple(Slip(**item) for item in data['slips']),
        assignments=tuple(Assignment(**item) for item in data['assignments']),
    )


def plan_from_json(payload: str) -> Plan:
    return plan_from_dict(json.loads(payload))


def parse_routes_text(text: str, main_number: int, main_sentence_ids: frozenset[int]) -> tuple[Route, ...]:
    """把 routes 文本解析为路由；任何行格式/重复入口/句次越界都抛 ValueError。"""
    if not isinstance(text, str):
        raise ValueError('routes 须为文本')
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise ValueError('routes 至少填写一行，每个入口一行')
    routes: list[Route] = []
    seen_entries: set[int] = set()
    for index, line in enumerate(lines, 1):
        fields = line.split()
        if len(fields) != 3:
            raise ValueError(
                f'routes 第 {index} 行须为三个空白分隔字段：入口独立句号、附样号、回位独立句号'
            )
        entry = parse_id(fields[0], f'第 {index} 行入口句编号')
        aside = parse_id(fields[1], f'第 {index} 行附样号')
        ret = parse_id(fields[2], f'第 {index} 行回位句编号')
        if entry not in main_sentence_ids:
            raise ValueError(f'第 {index} 行入口句编号 {entry} 不属于主印样 {main_number} 的句子')
        if ret not in main_sentence_ids:
            raise ValueError(f'第 {index} 行回位句编号 {ret} 不属于主印样 {main_number} 的句子')
        if entry in seen_entries:
            raise ValueError(f'入口句编号 {entry} 重复：同一入口在一轮中只能填一行')
        seen_entries.add(entry)
        routes.append(Route(row=index, entry=entry, aside=aside, ret=ret))
    return tuple(routes)


def _paper_count_for_chosen(routes: tuple[Route, ...], returns: tuple[int, ...], mask: int) -> int:
    """给定“走回条”的回位集合（位掩码）时所需的附纸张数。

    * 不走回条的 ``(附样, 回位)`` 组各需一张带固定回位的附纸；
    * 若某附样的全部回位都走回条，则该附样还需一张无固定回位的完整附纸供内容阅读。
    """
    chosen = {returns[i] for i in range(len(returns)) if (mask >> i) & 1}
    fixed_groups: set[tuple[int, int]] = set()
    aside_returns: dict[int, set[int]] = {}
    for route in routes:
        aside_returns.setdefault(route.aside, set()).add(route.ret)
        if route.ret not in chosen:
            fixed_groups.add((route.aside, route.ret))
    plain_papers = sum(1 for rets in aside_returns.values() if rets.issubset(chosen))
    return len(fixed_groups) + plain_papers


def _build_plan(
    main: int, paper_quota: int, slip_quota: int, routes: tuple[Route, ...],
    returns: tuple[int, ...], mask: int,
) -> Plan:
    chosen = {returns[i] for i in range(len(returns)) if (mask >> i) & 1}

    # 第一遍：为纸通道的 (附样, 固定回位) 组按首现行序分配纸号。
    papers: list[Paper] = []
    paper_no_by_group: dict[tuple[int, int], int] = {}
    for route in routes:
        if route.ret in chosen:
            continue
        key = (route.aside, route.ret)
        if key not in paper_no_by_group:
            number = len(papers) + 1
            paper_no_by_group[key] = number
            papers.append(Paper(no=number, aside=route.aside, fixed=route.ret))

    # 第二遍：回条通道入口的附纸内容复用同册已有固定纸；没有则补一张无固定回位纸。
    content_paper_by_aside: dict[int, int] = {}
    for route in routes:
        if route.ret not in chosen or route.aside in content_paper_by_aside:
            continue
        existing = [no for (aside, _ret), no in paper_no_by_group.items() if aside == route.aside]
        if existing:
            content_paper_by_aside[route.aside] = min(existing)
        else:
            papers.append(Paper(no=len(papers) + 1, aside=route.aside, fixed=None))
            content_paper_by_aside[route.aside] = len(papers)

    # 回条按回位首现序编号；同一回位跨入口、跨附样复用同一条号。
    slips: list[Slip] = []
    slip_no_by_return: dict[int, int] = {}
    for ret in returns:
        if ret in chosen:
            slips.append(Slip(no=len(slips) + 1, ret=ret))
            slip_no_by_return[ret] = len(slips)

    assignments: list[Assignment] = []
    for route in routes:
        if route.ret in chosen:
            paper_no = content_paper_by_aside[route.aside]
            slip_no = slip_no_by_return[route.ret]
        else:
            paper_no = paper_no_by_group[(route.aside, route.ret)]
            slip_no = None
        assignments.append(Assignment(
            row=route.row, entry=route.entry, aside=route.aside, ret=route.ret,
            paper=paper_no, slip=slip_no,
        ))

    return Plan(
        main=main, paper_quota=paper_quota, slip_quota=slip_quota,
        routes=routes, papers=tuple(papers), slips=tuple(slips),
        assignments=tuple(assignments),
    )


def _aside_return_masks(routes: tuple[Route, ...], returns: tuple[int, ...]) -> tuple[list[int], list[int]]:
    """每个附样覆盖的回位集合（位掩码），以及每个回位被多少种附样使用（g_r）。"""
    return_index = {ret: index for index, ret in enumerate(returns)}
    aside_masks: dict[int, int] = {}
    for route in routes:
        bit = 1 << return_index[route.ret]
        aside_masks[route.aside] = aside_masks.get(route.aside, 0) | bit
    masks = list(aside_masks.values())
    coverage = [0] * len(returns)
    for mask in masks:
        for index in range(len(returns)):
            if mask & (1 << index):
                coverage[index] += 1
    return masks, coverage


def _greedy_mask(
    routes: tuple[Route, ...], returns: tuple[int, ...],
    paper_quota: int, slip_quota: int,
) -> int | None:
    """快速规范构造：每步选使附纸数下降最多的回位走回条；同收益时优先靠后的首现回位
    （与小样例“早入口回位留在纸上、晚入口异回位走条”的口径一致）。可行即返回掩码。"""
    if _paper_count_for_chosen(routes, returns, 0) <= paper_quota:
        return 0
    masks, coverage = _aside_return_masks(routes, returns)
    mask = 0
    used = 0
    while used < slip_quota and used < len(returns):
        best_index = -1
        best_key = None
        for index in range(len(returns)):
            bit = 1 << index
            if mask & bit:
                continue
            # 把该回位加入回条集合后，新变为“全部回位都走条”的附样会补一张无固定纸（+1）。
            triggered = sum(1 for aside_mask in masks if (aside_mask & ~mask) == bit)
            marginal = -coverage[index] + triggered
            key = (marginal, -index)  # 收益最大（边际最负）；并列取首现更靠后者
            if best_key is None or key < best_key:
                best_key = key
                best_index = index
        mask |= 1 << best_index
        used += 1
        if _paper_count_for_chosen(routes, returns, mask) <= paper_quota:
            return mask
    return None


def _exact_mask(
    routes: tuple[Route, ...], returns: tuple[int, ...],
    paper_quota: int, slip_quota: int,
) -> int | None:
    """完备子集搜索（贪心未命中时的兜底）：每个回位决定“纸固定”或“回条”，
    skip 优先深度优先返回第一个满足两种额度的安排；显式栈避免递归深度限制。"""
    stack: list[tuple[int, int]] = [(0, 0)]
    while stack:
        index, mask = stack.pop()
        used_slips = mask.bit_count()
        if used_slips > slip_quota:
            continue
        if _paper_count_for_chosen(routes, returns, mask) <= paper_quota:
            return mask
        if index == len(returns):
            continue
        # 先压“选回条”，再压“走纸”，弹出时先走纸分支（skip-first）。
        if used_slips < slip_quota:
            stack.append((index + 1, mask | (1 << index)))
        stack.append((index + 1, mask))
    return None


def solve_plan(
    main: int, paper_quota: int, slip_quota: int, routes: tuple[Route, ...],
) -> Plan:
    """在额度内求一个规范可行安排；无解抛 Conflict（不产生任何发行件）。"""
    if not routes:
        raise ValueError('routes 至少填写一行')
    if paper_quota < 0 or slip_quota < 0:
        raise ValueError('额度须为非负整数')
    distinct_asides = tuple(dict.fromkeys(route.aside for route in routes))
    if paper_quota < len(distinct_asides):
        raise Conflict(
            f'附纸额度 {paper_quota} 张少于本轮所用 {len(distinct_asides)} 种附样，'
            '每种附样至少需要一张完整附纸，无法安排完整一轮。'
        )

    returns = tuple(dict.fromkeys(route.ret for route in routes))

    # 先快速构造规范安排（覆盖全部给定样例口径）；未命中再做完备搜索，保证
    # “有可行安排即应能签出”，且大路由表不会退化成指数等待。
    solution_mask = _greedy_mask(routes, returns, paper_quota, slip_quota)
    if solution_mask is None:
        solution_mask = _exact_mask(routes, returns, paper_quota, slip_quota)
    if solution_mask is None:
        raise Conflict(
            f'当班额度（附纸 {paper_quota} 张、回条 {slip_quota} 条）内没有可行安排：'
            '各入口的回位无法由不超过额度的固定回位附纸与回条唯一给出。'
            '请增加额度、让同文回位合并，或调整路由后重新预览。'
        )
    return _build_plan(main, paper_quota, slip_quota, routes, returns, solution_mask)

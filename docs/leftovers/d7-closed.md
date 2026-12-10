# D7 dead leftover chain — closed

**Closed:** 2026-09-25.
**Seat:** Planner, after Drawings and QA on the deletion PRs.

The pages `docs/leftovers/d7-x001.md` through `docs/leftovers/d7-x221.md` each described one empty leftover-slot walker, its `D7_*` sentinel, and (where the page named one) the matching flag. Those names are gone from `kenforma/`. This index replaces the 221 pages. None of those pages was kept: every page's sentinel and `declared_*leftover*` walker was absent from `kenforma/` when checked on 2026-09-25.

`declared_after_next_leftover_for` still appears in `tests/test_drawing_d7_dead_chain_guard.py`, only as a name the guard must reject if it is added back. It is not a live walker.

## Pull requests

Git log on `main` (`SG3a D7 batch`):

| PR | Commit | Batch | What it removed |
|---|---|---|---|
| #2545 | `305f19e2` | 1/4 | First 56 dead `declared_*_for` walkers and their sentinels, including `declared_leftover_slot_for` through `after_` ×53 |
| #2547 | `1f43bc0a` | 2/4 | Next 56: `after_` ×54 through ×109 |
| #2568 | `d2584a58` | 3/4 | Next 56: `after_` ×110 through ×165 |
| #2587 | `abddb1b2` | 4/4 | Last 56: `after_` ×166 through ×221, plus the dead-chain guard |

#2547 is batch 2/4. #2568 is batch 3/4. #2587 is batch 4/4. #2545 is batch 1/4; the lower-N pages were stale after it as well.

## What this close is not

The live kind-token walks (`declared_linear_dimension_for` and the other shop-sheet consumes) are still in `kenforma/geometry/dimension.py`. This index does not say richer Y14.41 draughting was re-verified. `DimensionKind` has 10 members; that count was checked in `tests/test_drawing_document_mbd.py`.

Three sheet-consume notes that named the removed early walkers were corrected in place, not deleted:

- `docs/leftover-slot-sheet-consume-2026-09-20/README.md`
- `docs/pairing-chrome-sheet-consume-2026-09-20/README.md`
- `docs/next-leftover-slot-sheet-consume-2026-09-20/README.md`

## Pages

Kept: none.

Collapsed into this file, then deleted (221). Reason for each: the sentinel and leftover walker the page names are absent from `kenforma/`.

- `d7-x001.md` — collapsed. Names checked in `kenforma/`: `declared_next_leftover_for`, `D7_(AFTER_×1)_NEXT_LEFTOVER`, `declared_(after_×1)_next_leftover_for`. All absent.
- `d7-x002.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×1)_next_leftover_for`, `D7_(AFTER_×2)_NEXT_LEFTOVER`, `declared_(after_×2)_next_leftover_for`. All absent.
- `d7-x003.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×2)_next_leftover_for`, `D7_(AFTER_×3)_NEXT_LEFTOVER`, `declared_(after_×3)_next_leftover_for`. All absent.
- `d7-x004.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×3)_next_leftover_for`, `D7_(AFTER_×4)_NEXT_LEFTOVER`, `declared_(after_×4)_next_leftover_for`. All absent.
- `d7-x005.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×4)_next_leftover_for`, `D7_(AFTER_×5)_NEXT_LEFTOVER`, `declared_(after_×5)_next_leftover_for`. All absent.
- `d7-x006.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×5)_next_leftover_for`, `D7_(AFTER_×6)_NEXT_LEFTOVER`, `declared_(after_×6)_next_leftover_for`. All absent.
- `d7-x007.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×6)_next_leftover_for`, `D7_(AFTER_×7)_NEXT_LEFTOVER`, `declared_(after_×7)_next_leftover_for`. All absent.
- `d7-x008.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×7)_next_leftover_for`, `D7_(AFTER_×8)_NEXT_LEFTOVER`, `declared_(after_×8)_next_leftover_for`. All absent.
- `d7-x009.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×8)_next_leftover_for`, `D7_(AFTER_×9)_NEXT_LEFTOVER`, `declared_(after_×9)_next_leftover_for`. All absent.
- `d7-x010.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×9)_next_leftover_for`, `D7_(AFTER_×10)_NEXT_LEFTOVER`, `declared_(after_×10)_next_leftover_for`. All absent.
- `d7-x011.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×10)_next_leftover_for`, `D7_(AFTER_×11)_NEXT_LEFTOVER`, `declared_(after_×11)_next_leftover_for`. All absent.
- `d7-x012.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×11)_next_leftover_for`, `D7_(AFTER_×12)_NEXT_LEFTOVER`, `declared_(after_×12)_next_leftover_for`. All absent.
- `d7-x013.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×12)_next_leftover_for`, `D7_(AFTER_×13)_NEXT_LEFTOVER`, `declared_(after_×13)_next_leftover_for`. All absent.
- `d7-x014.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×13)_next_leftover_for`, `D7_(AFTER_×14)_NEXT_LEFTOVER`, `declared_(after_×14)_next_leftover_for`. All absent.
- `d7-x015.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×14)_next_leftover_for`, `D7_(AFTER_×15)_NEXT_LEFTOVER`, `declared_(after_×15)_next_leftover_for`. All absent.
- `d7-x016.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×15)_next_leftover_for`, `D7_(AFTER_×16)_NEXT_LEFTOVER`, `declared_(after_×16)_next_leftover_for`. All absent.
- `d7-x017.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×16)_next_leftover_for`, `D7_(AFTER_×17)_NEXT_LEFTOVER`, `declared_(after_×17)_next_leftover_for`. All absent.
- `d7-x018.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×17)_next_leftover_for`, `D7_(AFTER_×18)_NEXT_LEFTOVER`, `declared_(after_×18)_next_leftover_for`. All absent.
- `d7-x019.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×18)_next_leftover_for`, `D7_(AFTER_×19)_NEXT_LEFTOVER`, `declared_(after_×19)_next_leftover_for`. All absent.
- `d7-x020.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×19)_next_leftover_for`, `D7_(AFTER_×20)_NEXT_LEFTOVER`, `declared_(after_×20)_next_leftover_for`. All absent.
- `d7-x021.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×20)_next_leftover_for`, `D7_(AFTER_×21)_NEXT_LEFTOVER`, `declared_(after_×21)_next_leftover_for`. All absent.
- `d7-x022.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×21)_next_leftover_for`, `D7_(AFTER_×22)_NEXT_LEFTOVER`, `declared_(after_×22)_next_leftover_for`. All absent.
- `d7-x023.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×22)_next_leftover_for`, `D7_(AFTER_×23)_NEXT_LEFTOVER`, `declared_(after_×23)_next_leftover_for`. All absent.
- `d7-x024.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×23)_next_leftover_for`, `D7_(AFTER_×24)_NEXT_LEFTOVER`, `declared_(after_×24)_next_leftover_for`. All absent.
- `d7-x025.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×24)_next_leftover_for`, `D7_(AFTER_×25)_NEXT_LEFTOVER`, `declared_(after_×25)_next_leftover_for`. All absent.
- `d7-x026.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×25)_next_leftover_for`, `D7_(AFTER_×26)_NEXT_LEFTOVER`, `declared_(after_×26)_next_leftover_for`. All absent.
- `d7-x027.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×26)_next_leftover_for`, `D7_(AFTER_×27)_NEXT_LEFTOVER`, `declared_(after_×27)_next_leftover_for`. All absent.
- `d7-x028.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×27)_next_leftover_for`, `D7_(AFTER_×28)_NEXT_LEFTOVER`, `declared_(after_×28)_next_leftover_for`. All absent.
- `d7-x029.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×28)_next_leftover_for`, `D7_(AFTER_×29)_NEXT_LEFTOVER`, `declared_(after_×29)_next_leftover_for`. All absent.
- `d7-x030.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×29)_next_leftover_for`, `D7_(AFTER_×30)_NEXT_LEFTOVER`, `declared_(after_×30)_next_leftover_for`. All absent.
- `d7-x031.md` — collapsed. Names checked in `kenforma/`: `declared_(after_×30)_next_leftover_for`, `D7_(AFTER_×31)_NEXT_LEFTOVER`, `declared_(after_×31)_next_leftover_for`. All absent.
- `d7-x032.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×32)_NEXT_LEFTOVER`, `declared_(after_×32)_next_leftover_for`. All absent.
- `d7-x033.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×33)_NEXT_LEFTOVER`, `declared_(after_×33)_next_leftover_for`. All absent.
- `d7-x034.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×34)_NEXT_LEFTOVER`, `declared_(after_×34)_next_leftover_for`. All absent.
- `d7-x035.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×35)_NEXT_LEFTOVER`, `declared_(after_×35)_next_leftover_for`. All absent.
- `d7-x036.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×36)_NEXT_LEFTOVER`, `declared_(after_×36)_next_leftover_for`. All absent.
- `d7-x037.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×37)_NEXT_LEFTOVER`, `declared_(after_×37)_next_leftover_for`. All absent.
- `d7-x038.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×38)_NEXT_LEFTOVER`, `declared_(after_×38)_next_leftover_for`. All absent.
- `d7-x039.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×39)_NEXT_LEFTOVER`, `declared_(after_×39)_next_leftover_for`. All absent.
- `d7-x040.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×40)_NEXT_LEFTOVER`, `declared_(after_×40)_next_leftover_for`. All absent.
- `d7-x041.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×41)_NEXT_LEFTOVER`, `declared_(after_×41)_next_leftover_for`. All absent.
- `d7-x042.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×42)_NEXT_LEFTOVER`, `declared_(after_×42)_next_leftover_for`. All absent.
- `d7-x043.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×43)_NEXT_LEFTOVER`, `declared_(after_×43)_next_leftover_for`. All absent.
- `d7-x044.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×44)_NEXT_LEFTOVER`, `declared_(after_×44)_next_leftover_for`. All absent.
- `d7-x045.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×45)_NEXT_LEFTOVER`, `declared_(after_×45)_next_leftover_for`. All absent.
- `d7-x046.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×46)_NEXT_LEFTOVER`, `declared_(after_×46)_next_leftover_for`. All absent.
- `d7-x047.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×47)_NEXT_LEFTOVER`, `declared_(after_×47)_next_leftover_for`. All absent.
- `d7-x048.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×48)_NEXT_LEFTOVER`, `declared_(after_×48)_next_leftover_for`. All absent.
- `d7-x049.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×49)_NEXT_LEFTOVER`, `declared_(after_×49)_next_leftover_for`. All absent.
- `d7-x050.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×50)_NEXT_LEFTOVER`, `declared_(after_×50)_next_leftover_for`. All absent.
- `d7-x051.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×51)_NEXT_LEFTOVER`, `declared_(after_×51)_next_leftover_for`. All absent.
- `d7-x052.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×52)_NEXT_LEFTOVER`, `declared_(after_×52)_next_leftover_for`. All absent.
- `d7-x053.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×53)_NEXT_LEFTOVER`, `declared_(after_×53)_next_leftover_for`. All absent.
- `d7-x054.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×54)_NEXT_LEFTOVER`, `declared_(after_×54)_next_leftover_for`. All absent.
- `d7-x055.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×55)_NEXT_LEFTOVER`, `declared_(after_×55)_next_leftover_for`. All absent.
- `d7-x056.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×56)_NEXT_LEFTOVER`, `declared_(after_×56)_next_leftover_for`. All absent.
- `d7-x057.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×57)_NEXT_LEFTOVER`, `declared_(after_×57)_next_leftover_for`. All absent.
- `d7-x058.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×58)_NEXT_LEFTOVER`, `declared_(after_×58)_next_leftover_for`. All absent.
- `d7-x059.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×59)_NEXT_LEFTOVER`, `declared_(after_×59)_next_leftover_for`. All absent.
- `d7-x060.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×60)_NEXT_LEFTOVER`, `declared_(after_×60)_next_leftover_for`. All absent.
- `d7-x061.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×61)_NEXT_LEFTOVER`, `declared_(after_×61)_next_leftover_for`. All absent.
- `d7-x062.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×62)_NEXT_LEFTOVER`, `declared_(after_×62)_next_leftover_for`. All absent.
- `d7-x063.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×63)_NEXT_LEFTOVER`, `declared_(after_×63)_next_leftover_for`. All absent.
- `d7-x064.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×64)_NEXT_LEFTOVER`, `declared_(after_×64)_next_leftover_for`. All absent.
- `d7-x065.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×65)_NEXT_LEFTOVER`, `declared_(after_×65)_next_leftover_for`. All absent.
- `d7-x066.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×66)_NEXT_LEFTOVER`, `declared_(after_×66)_next_leftover_for`. All absent.
- `d7-x067.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×67)_NEXT_LEFTOVER`, `declared_(after_×67)_next_leftover_for`. All absent.
- `d7-x068.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×68)_NEXT_LEFTOVER`, `declared_(after_×68)_next_leftover_for`. All absent.
- `d7-x069.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×69)_NEXT_LEFTOVER`, `declared_(after_×69)_next_leftover_for`. All absent.
- `d7-x070.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×70)_NEXT_LEFTOVER`, `declared_(after_×70)_next_leftover_for`. All absent.
- `d7-x071.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×71)_NEXT_LEFTOVER`, `declared_(after_×71)_next_leftover_for`. All absent.
- `d7-x072.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×72)_NEXT_LEFTOVER`, `declared_(after_×72)_next_leftover_for`. All absent.
- `d7-x073.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×73)_NEXT_LEFTOVER`, `declared_(after_×73)_next_leftover_for`. All absent.
- `d7-x074.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×74)_NEXT_LEFTOVER`, `declared_(after_×74)_next_leftover_for`. All absent.
- `d7-x075.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×75)_NEXT_LEFTOVER`, `declared_(after_×75)_next_leftover_for`. All absent.
- `d7-x076.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×76)_NEXT_LEFTOVER`, `declared_(after_×76)_next_leftover_for`. All absent.
- `d7-x077.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×77)_NEXT_LEFTOVER`, `declared_(after_×77)_next_leftover_for`. All absent.
- `d7-x078.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×78)_NEXT_LEFTOVER`, `declared_(after_×78)_next_leftover_for`. All absent.
- `d7-x079.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×79)_NEXT_LEFTOVER`, `declared_(after_×79)_next_leftover_for`. All absent.
- `d7-x080.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×80)_NEXT_LEFTOVER`, `declared_(after_×80)_next_leftover_for`. All absent.
- `d7-x081.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×81)_NEXT_LEFTOVER`, `declared_(after_×81)_next_leftover_for`. All absent.
- `d7-x082.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×82)_NEXT_LEFTOVER`, `declared_(after_×82)_next_leftover_for`. All absent.
- `d7-x083.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×83)_NEXT_LEFTOVER`, `declared_(after_×83)_next_leftover_for`. All absent.
- `d7-x084.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×84)_NEXT_LEFTOVER`, `declared_(after_×84)_next_leftover_for`. All absent.
- `d7-x085.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×85)_NEXT_LEFTOVER`, `declared_(after_×85)_next_leftover_for`. All absent.
- `d7-x086.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×86)_NEXT_LEFTOVER`, `declared_(after_×86)_next_leftover_for`. All absent.
- `d7-x087.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×87)_NEXT_LEFTOVER`, `declared_(after_×87)_next_leftover_for`. All absent.
- `d7-x088.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×88)_NEXT_LEFTOVER`, `declared_(after_×88)_next_leftover_for`. All absent.
- `d7-x089.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×89)_NEXT_LEFTOVER`, `declared_(after_×89)_next_leftover_for`. All absent.
- `d7-x090.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×90)_NEXT_LEFTOVER`, `declared_(after_×90)_next_leftover_for`. All absent.
- `d7-x091.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×91)_NEXT_LEFTOVER`, `declared_(after_×91)_next_leftover_for`. All absent.
- `d7-x092.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×92)_NEXT_LEFTOVER`, `declared_(after_×92)_next_leftover_for`. All absent.
- `d7-x093.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×93)_NEXT_LEFTOVER`, `declared_(after_×93)_next_leftover_for`. All absent.
- `d7-x094.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×94)_NEXT_LEFTOVER`, `declared_(after_×94)_next_leftover_for`. All absent.
- `d7-x095.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×95)_NEXT_LEFTOVER`, `declared_(after_×95)_next_leftover_for`. All absent.
- `d7-x096.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×96)_NEXT_LEFTOVER`, `declared_(after_×96)_next_leftover_for`. All absent.
- `d7-x097.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×97)_NEXT_LEFTOVER`, `declared_(after_×97)_next_leftover_for`. All absent.
- `d7-x098.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×98)_NEXT_LEFTOVER`, `declared_(after_×98)_next_leftover_for`. All absent.
- `d7-x099.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×99)_NEXT_LEFTOVER`, `declared_(after_×99)_next_leftover_for`. All absent.
- `d7-x100.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×100)_NEXT_LEFTOVER`, `declared_(after_×100)_next_leftover_for`. All absent.
- `d7-x101.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×101)_NEXT_LEFTOVER`, `declared_(after_×101)_next_leftover_for`. All absent.
- `d7-x102.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×102)_NEXT_LEFTOVER`, `declared_(after_×102)_next_leftover_for`. All absent.
- `d7-x103.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×103)_NEXT_LEFTOVER`, `declared_(after_×103)_next_leftover_for`. All absent.
- `d7-x104.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×104)_NEXT_LEFTOVER`, `declared_(after_×104)_next_leftover_for`. All absent.
- `d7-x105.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×105)_NEXT_LEFTOVER`, `declared_(after_×105)_next_leftover_for`. All absent.
- `d7-x106.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×106)_NEXT_LEFTOVER`, `declared_(after_×106)_next_leftover_for`. All absent.
- `d7-x107.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×107)_NEXT_LEFTOVER`, `declared_(after_×107)_next_leftover_for`. All absent.
- `d7-x108.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×108)_NEXT_LEFTOVER`, `declared_(after_×108)_next_leftover_for`. All absent.
- `d7-x109.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×109)_NEXT_LEFTOVER`, `declared_(after_×109)_next_leftover_for`. All absent.
- `d7-x110.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×110)_NEXT_LEFTOVER`, `declared_(after_×110)_next_leftover_for`. All absent.
- `d7-x111.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×111)_NEXT_LEFTOVER`, `declared_(after_×111)_next_leftover_for`. All absent.
- `d7-x112.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×112)_NEXT_LEFTOVER`, `declared_(after_×112)_next_leftover_for`. All absent.
- `d7-x113.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×113)_NEXT_LEFTOVER`, `declared_(after_×113)_next_leftover_for`. All absent.
- `d7-x114.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×114)_NEXT_LEFTOVER`, `declared_(after_×114)_next_leftover_for`. All absent.
- `d7-x115.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×115)_NEXT_LEFTOVER`, `declared_(after_×115)_next_leftover_for`. All absent.
- `d7-x116.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×116)_NEXT_LEFTOVER`, `declared_(after_×116)_next_leftover_for`. All absent.
- `d7-x117.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×117)_NEXT_LEFTOVER`, `declared_(after_×117)_next_leftover_for`. All absent.
- `d7-x118.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×118)_NEXT_LEFTOVER`, `declared_(after_×118)_next_leftover_for`. All absent.
- `d7-x119.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×119)_NEXT_LEFTOVER`, `declared_(after_×119)_next_leftover_for`. All absent.
- `d7-x120.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×120)_NEXT_LEFTOVER`, `declared_(after_×120)_next_leftover_for`. All absent.
- `d7-x121.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×121)_NEXT_LEFTOVER`, `declared_(after_×121)_next_leftover_for`. All absent.
- `d7-x122.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×122)_NEXT_LEFTOVER`, `declared_(after_×122)_next_leftover_for`. All absent.
- `d7-x123.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×123)_NEXT_LEFTOVER`, `declared_(after_×123)_next_leftover_for`. All absent.
- `d7-x124.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×124)_NEXT_LEFTOVER`, `declared_(after_×124)_next_leftover_for`. All absent.
- `d7-x125.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×125)_NEXT_LEFTOVER`, `declared_(after_×125)_next_leftover_for`. All absent.
- `d7-x126.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×126)_NEXT_LEFTOVER`, `declared_(after_×126)_next_leftover_for`. All absent.
- `d7-x127.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×127)_NEXT_LEFTOVER`, `declared_(after_×127)_next_leftover_for`. All absent.
- `d7-x128.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×128)_NEXT_LEFTOVER`, `declared_(after_×128)_next_leftover_for`. All absent.
- `d7-x129.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×129)_NEXT_LEFTOVER`, `declared_(after_×129)_next_leftover_for`. All absent.
- `d7-x130.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×130)_NEXT_LEFTOVER`, `declared_(after_×130)_next_leftover_for`. All absent.
- `d7-x131.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×131)_NEXT_LEFTOVER`, `declared_(after_×131)_next_leftover_for`. All absent.
- `d7-x132.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×132)_NEXT_LEFTOVER`, `declared_(after_×132)_next_leftover_for`. All absent.
- `d7-x133.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×133)_NEXT_LEFTOVER`, `declared_(after_×133)_next_leftover_for`. All absent.
- `d7-x134.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×134)_NEXT_LEFTOVER`, `declared_(after_×134)_next_leftover_for`. All absent.
- `d7-x135.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×135)_NEXT_LEFTOVER`, `declared_(after_×135)_next_leftover_for`. All absent.
- `d7-x136.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×136)_NEXT_LEFTOVER`, `declared_(after_×136)_next_leftover_for`. All absent.
- `d7-x137.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×137)_NEXT_LEFTOVER`, `declared_(after_×137)_next_leftover_for`. All absent.
- `d7-x138.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×138)_NEXT_LEFTOVER`, `declared_(after_×138)_next_leftover_for`. All absent.
- `d7-x139.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×139)_NEXT_LEFTOVER`, `declared_(after_×139)_next_leftover_for`. All absent.
- `d7-x140.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×140)_NEXT_LEFTOVER`, `declared_(after_×140)_next_leftover_for`. All absent.
- `d7-x141.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×141)_NEXT_LEFTOVER`, `declared_(after_×141)_next_leftover_for`. All absent.
- `d7-x142.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×142)_NEXT_LEFTOVER`, `declared_(after_×142)_next_leftover_for`. All absent.
- `d7-x143.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×143)_NEXT_LEFTOVER`, `declared_(after_×143)_next_leftover_for`. All absent.
- `d7-x144.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×144)_NEXT_LEFTOVER`, `declared_(after_×144)_next_leftover_for`. All absent.
- `d7-x145.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×145)_NEXT_LEFTOVER`, `declared_(after_×145)_next_leftover_for`. All absent.
- `d7-x146.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×146)_NEXT_LEFTOVER`, `declared_(after_×146)_next_leftover_for`. All absent.
- `d7-x147.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×147)_NEXT_LEFTOVER`, `declared_(after_×147)_next_leftover_for`. All absent.
- `d7-x148.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×148)_NEXT_LEFTOVER`, `declared_(after_×148)_next_leftover_for`. All absent.
- `d7-x149.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×149)_NEXT_LEFTOVER`, `declared_(after_×149)_next_leftover_for`. All absent.
- `d7-x150.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×150)_NEXT_LEFTOVER`, `declared_(after_×150)_next_leftover_for`. All absent.
- `d7-x151.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×151)_NEXT_LEFTOVER`, `declared_(after_×151)_next_leftover_for`. All absent.
- `d7-x152.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×152)_NEXT_LEFTOVER`, `declared_(after_×152)_next_leftover_for`. All absent.
- `d7-x153.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×153)_NEXT_LEFTOVER`, `declared_(after_×153)_next_leftover_for`. All absent.
- `d7-x154.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×154)_NEXT_LEFTOVER`, `declared_(after_×154)_next_leftover_for`. All absent.
- `d7-x155.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×155)_NEXT_LEFTOVER`, `declared_(after_×155)_next_leftover_for`. All absent.
- `d7-x156.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×156)_NEXT_LEFTOVER`, `declared_(after_×156)_next_leftover_for`. All absent.
- `d7-x157.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×157)_NEXT_LEFTOVER`, `declared_(after_×157)_next_leftover_for`. All absent.
- `d7-x158.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×158)_NEXT_LEFTOVER`, `declared_(after_×158)_next_leftover_for`. All absent.
- `d7-x159.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×159)_NEXT_LEFTOVER`, `declared_(after_×159)_next_leftover_for`. All absent.
- `d7-x160.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×160)_NEXT_LEFTOVER`, `declared_(after_×160)_next_leftover_for`. All absent.
- `d7-x161.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×161)_NEXT_LEFTOVER`, `declared_(after_×161)_next_leftover_for`. All absent.
- `d7-x162.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×162)_NEXT_LEFTOVER`, `declared_(after_×162)_next_leftover_for`. All absent.
- `d7-x163.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×163)_NEXT_LEFTOVER`, `declared_(after_×163)_next_leftover_for`. All absent.
- `d7-x164.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×164)_NEXT_LEFTOVER`, `declared_(after_×164)_next_leftover_for`. All absent.
- `d7-x165.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×165)_NEXT_LEFTOVER`, `declared_(after_×165)_next_leftover_for`. All absent.
- `d7-x166.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×166)_NEXT_LEFTOVER`, `declared_(after_×166)_next_leftover_for`. All absent.
- `d7-x167.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×167)_NEXT_LEFTOVER`, `declared_(after_×167)_next_leftover_for`. All absent.
- `d7-x168.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×168)_NEXT_LEFTOVER`, `declared_(after_×168)_next_leftover_for`. All absent.
- `d7-x169.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×169)_NEXT_LEFTOVER`, `declared_(after_×169)_next_leftover_for`. All absent.
- `d7-x170.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×170)_NEXT_LEFTOVER`, `declared_(after_×170)_next_leftover_for`. All absent.
- `d7-x171.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×171)_NEXT_LEFTOVER`, `declared_(after_×171)_next_leftover_for`. All absent.
- `d7-x172.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×172)_NEXT_LEFTOVER`, `declared_(after_×172)_next_leftover_for`. All absent.
- `d7-x173.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×173)_NEXT_LEFTOVER`, `declared_(after_×173)_next_leftover_for`. All absent.
- `d7-x174.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×174)_NEXT_LEFTOVER`, `declared_(after_×174)_next_leftover_for`. All absent.
- `d7-x175.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×175)_NEXT_LEFTOVER`, `declared_(after_×175)_next_leftover_for`. All absent.
- `d7-x176.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×176)_NEXT_LEFTOVER`, `declared_(after_×176)_next_leftover_for`. All absent.
- `d7-x177.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×177)_NEXT_LEFTOVER`, `declared_(after_×177)_next_leftover_for`. All absent.
- `d7-x178.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×178)_NEXT_LEFTOVER`, `declared_(after_×178)_next_leftover_for`. All absent.
- `d7-x179.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×179)_NEXT_LEFTOVER`, `declared_(after_×179)_next_leftover_for`. All absent.
- `d7-x180.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×180)_NEXT_LEFTOVER`, `declared_(after_×180)_next_leftover_for`. All absent.
- `d7-x181.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×181)_NEXT_LEFTOVER`, `declared_(after_×181)_next_leftover_for`. All absent.
- `d7-x182.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×182)_NEXT_LEFTOVER`, `declared_(after_×182)_next_leftover_for`. All absent.
- `d7-x183.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×183)_NEXT_LEFTOVER`, `declared_(after_×183)_next_leftover_for`. All absent.
- `d7-x184.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×184)_NEXT_LEFTOVER`, `declared_(after_×184)_next_leftover_for`. All absent.
- `d7-x185.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×185)_NEXT_LEFTOVER`, `declared_(after_×185)_next_leftover_for`. All absent.
- `d7-x186.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×186)_NEXT_LEFTOVER`, `declared_(after_×186)_next_leftover_for`. All absent.
- `d7-x187.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×187)_NEXT_LEFTOVER`, `declared_(after_×187)_next_leftover_for`. All absent.
- `d7-x188.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×188)_NEXT_LEFTOVER`, `declared_(after_×188)_next_leftover_for`. All absent.
- `d7-x189.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×189)_NEXT_LEFTOVER`, `declared_(after_×189)_next_leftover_for`. All absent.
- `d7-x190.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×190)_NEXT_LEFTOVER`, `declared_(after_×190)_next_leftover_for`. All absent.
- `d7-x191.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×191)_NEXT_LEFTOVER`, `declared_(after_×191)_next_leftover_for`. All absent.
- `d7-x192.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×192)_NEXT_LEFTOVER`, `declared_(after_×192)_next_leftover_for`. All absent.
- `d7-x193.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×193)_NEXT_LEFTOVER`, `declared_(after_×193)_next_leftover_for`. All absent.
- `d7-x194.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×194)_NEXT_LEFTOVER`, `declared_(after_×194)_next_leftover_for`. All absent.
- `d7-x195.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×195)_NEXT_LEFTOVER`, `declared_(after_×195)_next_leftover_for`. All absent.
- `d7-x196.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×196)_NEXT_LEFTOVER`, `declared_(after_×196)_next_leftover_for`. All absent.
- `d7-x197.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×197)_NEXT_LEFTOVER`, `declared_(after_×197)_next_leftover_for`. All absent.
- `d7-x198.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×198)_NEXT_LEFTOVER`, `declared_(after_×198)_next_leftover_for`. All absent.
- `d7-x199.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×199)_NEXT_LEFTOVER`, `declared_(after_×199)_next_leftover_for`. All absent.
- `d7-x200.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×200)_NEXT_LEFTOVER`, `declared_(after_×200)_next_leftover_for`. All absent.
- `d7-x201.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×201)_NEXT_LEFTOVER`, `declared_(after_×201)_next_leftover_for`. All absent.
- `d7-x202.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×202)_NEXT_LEFTOVER`, `declared_(after_×202)_next_leftover_for`. All absent.
- `d7-x203.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×203)_NEXT_LEFTOVER`, `declared_(after_×203)_next_leftover_for`. All absent.
- `d7-x204.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×204)_NEXT_LEFTOVER`, `declared_(after_×204)_next_leftover_for`. All absent.
- `d7-x205.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×205)_NEXT_LEFTOVER`, `declared_(after_×205)_next_leftover_for`. All absent.
- `d7-x206.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×206)_NEXT_LEFTOVER`, `declared_(after_×206)_next_leftover_for`. All absent.
- `d7-x207.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×207)_NEXT_LEFTOVER`, `declared_(after_×207)_next_leftover_for`. All absent.
- `d7-x208.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×208)_NEXT_LEFTOVER`, `declared_(after_×208)_next_leftover_for`. All absent.
- `d7-x209.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×209)_NEXT_LEFTOVER`, `declared_(after_×209)_next_leftover_for`. All absent.
- `d7-x210.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×210)_NEXT_LEFTOVER`, `declared_(after_×210)_next_leftover_for`. All absent.
- `d7-x211.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×211)_NEXT_LEFTOVER`, `declared_(after_×211)_next_leftover_for`. All absent.
- `d7-x212.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×212)_NEXT_LEFTOVER`, `declared_(after_×212)_next_leftover_for`. All absent.
- `d7-x213.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×213)_NEXT_LEFTOVER`, `declared_(after_×213)_next_leftover_for`. All absent.
- `d7-x214.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×214)_NEXT_LEFTOVER`, `declared_(after_×214)_next_leftover_for`. All absent.
- `d7-x215.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×215)_NEXT_LEFTOVER`, `declared_(after_×215)_next_leftover_for`. All absent.
- `d7-x216.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×216)_NEXT_LEFTOVER`, `declared_(after_×216)_next_leftover_for`. All absent.
- `d7-x217.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×217)_NEXT_LEFTOVER`, `declared_(after_×217)_next_leftover_for`. All absent.
- `d7-x218.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×218)_NEXT_LEFTOVER`, `declared_(after_×218)_next_leftover_for`. All absent.
- `d7-x219.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×219)_NEXT_LEFTOVER`, `declared_(after_×219)_next_leftover_for`. All absent.
- `d7-x220.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×220)_NEXT_LEFTOVER`, `declared_(after_×220)_next_leftover_for`. All absent.
- `d7-x221.md` — collapsed. Names checked in `kenforma/`: `D7_(AFTER_×221)_NEXT_LEFTOVER`, `declared_(after_×221)_next_leftover_for`. All absent.

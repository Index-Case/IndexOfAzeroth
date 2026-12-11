-- The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
local ADDON, ns = ...

local UI = ns.UI
local C = UI.C

local P = { W = 250, PAD = 8, TAB_W = 14, TAB_H = 44, TAB_TOP = 12, TAB_GAP = 4, MOST_H = 360, SLIDE = 0.2,
            GAP = 8, LINE_GAP = 2, PULSE = 6, PULSE_BEAT = 1.2, out = 0, pulse = nil }
ns.GroupPanel = P

P.ICON, P.ICON_GAP = 14, 3
local ICONS = "Interface\\Icons\\"
P.STATE = {
  online = { ICONS .. "INV_Misc_Gem_Emerald_02", "game.group-panel.status.online" },
  busy = { ICONS .. "Spell_Holy_DivineProtection", "game.group-panel.status.busy" },
  away = { ICONS .. "Spell_Holy_ElunesGrace", "game.group-panel.status.away" },
  invisible = { ICONS .. "Ability_Stealth", "game.group-panel.status.invisible" },
  offline = { ICONS .. "Ability_Vanish", "game.group-panel.status.offline" },
  left = { ICONS .. "Ability_Rogue_Sprint", "game.group-panel.status.left" },
  reloading = { ICONS .. "Spell_Frost_Stun", "game.group-panel.status.reloading" },
  loading = { ICONS .. "Spell_Arcane_PortalDalaran", "game.group-panel.status.loading" },
  unknown = { ICONS .. "INV_Misc_QuestionMark", "game.group-panel.status.unknown" },
}
P.MARK = {
  holder = { ICONS .. "INV_Banner_02", "game.group-panel.mark.holder" },
  yes = { ICONS .. "INV_Misc_Note_01", "game.group-panel.mark.yes" },
  no = { "Interface\\Buttons\\UI-GroupLoot-Pass-Up", "game.group-panel.mark.no" },
  asked = { "Interface\\GossipFrame\\IncompleteQuestIcon", "game.group-panel.mark.asked" },
  ready = { "Interface\\Cursor\\thumbsup", "game.group-panel.mark.ready" },
  unready = { ICONS .. "Spell_Shadow_SacrificialShield", "game.group-panel.mark.unready" },
  ["break"] = { ICONS .. "Spell_Misc_Drink", "game.group-panel.mark.break" },
  food = { ICONS .. "INV_Misc_Food_15", "game.group-panel.mark.food" },
  repair = { ICONS .. "Ability_Repair", "game.group-panel.mark.repair" },
  soon = { ICONS .. "INV_Misc_PocketWatch_01", "game.group-panel.mark.soon" },
  reload = { "Interface\\PaperDollInfoFrame\\UI-GearManager-Undo", "game.group-panel.mark.reload" },
}

local function Kept() return ns.GuideSaved() end
function P.Open() return Kept().groupOpen == true end


local tab = CreateFrame("Button", nil, UIParent, "BackdropTemplate")
tab:SetSize(P.TAB_W, P.TAB_H)
UI.Skin(tab, C.bg, C.edge)
tab.arrow = tab:CreateTexture(nil, "ARTWORK")
tab.arrow:SetPoint("TOP", 0, -6)
tab.arrow:SetSize(12, 12)
tab.arrow:SetTexture("Interface\\ChatFrame\\ChatFrameExpandArrow")
tab.count = UI.Text(tab, "GameFontNormalSmall", C.gold, "CENTER")
tab.count:SetPoint("BOTTOM", 0, 6)
tab:Hide()
tab:SetScript("OnClick", function()
  Kept().groupOpen = not P.Open() or nil
  P.Render()
end)
tab:SetScript("OnEnter", function(self)
  GameTooltip:SetOwner(self, "ANCHOR_TOP")
  GameTooltip:AddLine(ns.Word("game.group-panel.tip"), 1, 1, 1, true)
  GameTooltip:AddLine(ns.Word("game.group-panel.tip-status"), C.muted[1], C.muted[2], C.muted[3], true)
  GameTooltip:AddLine(ns.Word("game.group-panel.tip-marks"), C.muted[1], C.muted[2], C.muted[3], true)
  GameTooltip:Show()
end)
tab:SetScript("OnLeave", function() GameTooltip:Hide() end)
P.tab = tab
tab.glow = tab:CreateTexture(nil, "OVERLAY")
tab.glow:SetAllPoints()
tab.glow:SetColorTexture(C.gold[1], C.gold[2], C.gold[3], 1)
tab.glow:SetBlendMode("ADD")
tab.glow:SetAlpha(0)
function P.Glow(t) return 0.55 * (0.5 - 0.5 * math.cos(2 * math.pi * t / P.PULSE_BEAT)) end
ns.OnTick(tab, ns.Word("game.group-panel.name"), nil, function()
  local now, p = GetTime(), P.pulse
  if p and p.till and now >= p.till then P.pulse, p = nil, nil end
  tab.glow:SetAlpha(p and P.Glow(now - p.from) or 0)
end)

function P.Notice()
  local now = GetTime()
  if ns.InFight() then
    P.pulse = { from = now, waiting = true }
  else
    Kept().groupOpen = true
    P.pulse = { from = now, till = now + P.PULSE }
  end
  P.Render()
end
ns.On("PLAYER_REGEN_ENABLED", function()
  if P.pulse and P.pulse.waiting then P.Notice() end
end)

local box = UI.Box(UIParent, C.bg, C.edge, "MEDIUM")
box:SetWidth(P.W)
box:Hide()
box.title = UI.Text(box, "GameFontNormal", C.gold)
box.title:SetPoint("TOPLEFT", P.PAD, -P.PAD)
box.title:SetText(ns.Word("game.group-panel.title"))
box.scroll = UI.Scroller(box)
box.scroll:SetPoint("TOPLEFT", box.title, "BOTTOMLEFT", 0, -6)
box.scroll:SetPoint("BOTTOMRIGHT", -P.PAD, P.PAD)
P.box = box

P.rows = {}
local function Row(k)
  if P.rows[k] then return P.rows[k] end
  local child = box.scroll.child
  local r = { name = UI.Text(child, "GameFontNormal", C.ivory), icons = {},
              step = UI.Text(child, "GameFontHighlightSmall", C.ivory), counts = {},
              wait = UI.Text(child, "GameFontNormalSmall", C.yellow) }
  r.name:SetWordWrap(false)
  P.rows[k] = r
  return r
end
local function Icon(r, i)
  if r.icons[i] then return r.icons[i] end
  local f = CreateFrame("Frame", nil, box.scroll.child)
  f:SetSize(P.ICON, P.ICON)
  f.tex = f:CreateTexture(nil, "ARTWORK")
  f.tex:SetAllPoints()
  f:EnableMouse(true)
  f:SetScript("OnEnter", function(self)
    GameTooltip:SetOwner(self, "ANCHOR_TOP")
    GameTooltip:AddLine(self.tip or "", 1, 1, 1, true)
    GameTooltip:Show()
  end)
  f:SetScript("OnLeave", function() GameTooltip:Hide() end)
  r.icons[i] = f
  return f
end
P.IconOf = Icon
function P.Icons(m)
  if m.join then return {} end
  local out = { { P.STATE[m.gone or m.status] or P.STATE.online } }
  if m.reload and not m.gone then out[#out + 1] = { P.MARK.reload } end
  if m.mark then
    out[#out + 1] = { m.mark.ready and P.MARK.ready or P.MARK[ns.GroupChat.Reason(m.mark.why) or "unready"] }
  end
  if m.holder then out[#out + 1] = { P.MARK.holder }
  elseif m.answer then out[#out + 1] = { P.MARK[m.answer] or P.MARK.asked } end
  return out
end
local function RowKey(r)
  if not r.key then
    r.key = UI.FlatButton(box.scroll.child, "", 96, function(b) if b.on and not b.off then b.on() end end)
    r.key:Hide()
  end
  return r.key
end
local function CountLine(r, i)
  if not r.counts[i] then r.counts[i] = UI.Text(box.scroll.child, "GameFontHighlightSmall", C.ivory) end
  return r.counts[i]
end

local function Note(name, keys)
  if P[name] then return P[name] end
  local child = box.scroll.child
  local n = { title = UI.Text(child, "GameFontNormal", C.gold), text = UI.Text(child, "GameFontHighlightSmall", C.ivory), keys = {} }
  for i, k in ipairs(keys) do
    n.keys[i] = UI.FlatButton(child, ns.Word(k[1]), 88, k[2])
    if k[3] then n.keys[i]:SetScript("OnMouseDown", k[3]) end
  end
  P[name] = n
  return n
end
local function OfferNote()
  return Note("offerNote", { { "game.group-panel.offer.yes", function() ns.GroupChat.AnswerOffer(true) end },
                             { "game.group-panel.offer.no", function() ns.GroupChat.AnswerOffer(false) end } })
end
local function MakingNote()
  return Note("makingNote", { { "game.group-panel.making.reload", function() ns.Reload() end, function() ns.ReloadPressed() end } })
end
local function HideNote(n)
  if not n then return end
  n.title:Hide(); n.text:Hide()
  for _, k in ipairs(n.keys) do k:Hide() end
end
local function LayNote(n, title, text, y, width)
  for _, fs in ipairs({ { n.title, title }, { n.text, text } }) do
    fs[1]:SetText(fs[2])
    fs[1]:ClearAllPoints()
    fs[1]:SetPoint("TOPLEFT", box.scroll.child, "TOPLEFT", 0, -y)
    fs[1]:SetWidth(width)
    fs[1]:Show()
    y = y + (fs[1]:GetStringHeight() or 12) + P.LINE_GAP
  end
  y = y + 4
  return y + UI.LayKeys(n.keys, box.scroll.child, 0, y, width, 88, 6, 26) + 26 + P.GAP
end

function P.LayNotes(width)
  local K, y = ns.GroupChat, 0
  HideNote(P.offerNote)
  HideNote(P.makingNote)
  if K.offer then
    local w = K.OfferWords(K.offer)
    y = LayNote(OfferNote(), w.title, w.text, y, width)
  end
  if K.making then
    y = LayNote(MakingNote(), ns.Word("game.group-panel.making.title", { names = K.Names(K.making.names) }),
                ns.Word("game.group-panel.making.text"), y, width)
  end
  return y
end

local WHY_WORDS = { ["break"] = "game.group-panel.ready.why.break", food = "game.group-panel.ready.why.food",
                    repair = "game.group-panel.ready.why.repair", soon = "game.group-panel.ready.why.soon" }
local function ReadyKeys()
  if P.ready then return P.ready end
  local child, K = box.scroll.child, ns.GroupChat
  local n = { line = UI.Text(child, "GameFontNormal", C.green), why = {} }
  n.key = UI.FlatButton(child, ns.Word("game.group-panel.ready.key"), 88, function()
    local mine = K.MineInPlan(K.PanelMembers())
    K.SetReady(not (mine and mine.mark and mine.mark.ready))
  end)
  n.key:HookScript("OnEnter", function(self)
    GameTooltip:SetOwner(self, "ANCHOR_TOP")
    GameTooltip:AddLine(self.tip or "", 1, 1, 1, true)
    GameTooltip:Show()
  end)
  n.key:HookScript("OnLeave", function() GameTooltip:Hide() end)
  for i, why in ipairs(K.REASONS) do
    n.why[i] = UI.FlatButton(child, ns.Word(WHY_WORDS[why]), 104, function() K.SetReady(false, why) end)
  end
  P.ready = n
  return n
end
function P.LayReady(members, y, width)
  local K, n = ns.GroupChat, P.ready
  if n then
    n.line:Hide(); n.key:Hide()
    for _, b in ipairs(n.why) do b:Hide() end
  end
  local mine = K.MineInPlan(members)
  if not mine then return y end
  n = ReadyKeys()
  if K.Everyone(members) then
    n.line:SetText(ns.Word("game.group-panel.ready.everyone"))
    n.line:ClearAllPoints()
    n.line:SetPoint("TOPLEFT", box.scroll.child, "TOPLEFT", 0, -y)
    n.line:SetWidth(width)
    n.line:Show()
    y = y + (n.line:GetStringHeight() or 14) + P.LINE_GAP + 2
  end
  local ready = mine.mark and mine.mark.ready or false
  n.key:SetSelected(ready)
  n.key.tip = ns.Word(ready and "game.group-panel.ready.tip.off" or "game.group-panel.ready.tip")
  local keys = { n.key }
  if ready then for _, b in ipairs(n.why) do keys[#keys + 1] = b end end
  return y + UI.LayKeys(keys, box.scroll.child, 0, y, width, 104, 6, 26) + 26 + P.GAP
end

function P.Lay(members)
  local width = P.W - 2 * P.PAD - 6
  local y = P.LayReady(members, P.LayNotes(width), width)
  if #members == 0 and y > 0 then y = y - P.GAP end
  for _, r in pairs(P.rows) do
    r.name:Hide(); r.step:Hide(); r.wait:Hide()
    if r.key then r.key:Hide() end
    for _, c in ipairs(r.counts) do c:Hide() end
    for _, f in ipairs(r.icons) do f:Hide() end
  end
  local function Key(r, label, on, off)
    local b = RowKey(r)
    b.label:SetText(label)
    b.on, b.off = on, off
    b.label:SetTextColor(unpack(off and C.muted or C.gold))
    y = y + ns.UI.LayKeys({ b }, box.scroll.child, 0, y, width, 96, 6, 26) + 26
  end
  local waiting = ns.GroupChat.Waiting(members)
  local function Put(fs, gap)
    fs:ClearAllPoints()
    fs:SetPoint("TOPLEFT", box.scroll.child, "TOPLEFT", 0, -y)
    fs:SetWidth(width)
    fs:Show()
    y = y + (fs:GetStringHeight() or 12) + (gap or P.LINE_GAP)
  end
  for k, m in ipairs(members) do
    local r = Row(k)
    local grey = m.gone ~= nil
    local right = width
    for i, icon in ipairs(P.Icons(m)) do
      local f, look = Icon(r, i), icon[1]
      f.tex:SetTexture(look[1])
      if look[1]:find(ICONS, 1, true) == 1 then f.tex:SetTexCoord(0.08, 0.92, 0.08, 0.92) else f.tex:SetTexCoord(0, 1, 0, 1) end
      f.tip = icon[2] or ns.Word(look[2])
      f:ClearAllPoints()
      f:SetPoint("TOPRIGHT", box.scroll.child, "TOPLEFT", right, -y - 1)
      f:Show()
      right = right - P.ICON - P.ICON_GAP
    end
    local mine = m.you and (" " .. ns.Word("game.group-panel.you")) or ""
    r.name:SetText(m.name .. mine)
    r.name:SetTextColor(unpack(grey and C.muted or UI.ClassColour(m.class)))
    r.name:ClearAllPoints()
    r.name:SetPoint("TOPLEFT", box.scroll.child, "TOPLEFT", 0, -y)
    r.name:SetWidth(right - P.ICON_GAP)
    r.name:Show()
    y = y + (r.name:GetStringHeight() or 14) + P.LINE_GAP
    local out = m.outside or m.notIn
    r.step:SetText(m.join and ns.Word("game.group-panel.join.line", { names = ns.GroupChat.Names(m.join) })
      or out and ns.Word("game.group-panel.outside") or m.step or ns.Word("game.group-panel.no-step"))
    r.step:SetTextColor(unpack((grey or out) and C.muted or C.ivory))
    Put(r.step)
    if m.outside then
      Key(r, ns.Word(m.asked and "game.group-panel.again.asked" or "game.group-panel.again"),
          function() ns.GroupChat.AskAgain(m.guid) end, m.asked)
    elseif m.join then
      Key(r, ns.Word("game.group-panel.join"), function() ns.GroupChat.JoinPlan() end, ns.GroupChat.joined == m.plan)
    end
    for i, c in ipairs(m.counts or {}) do
      local fs = CountLine(r, i)
      fs:SetText(ns.Word("game.group-panel.count", { have = c.have, need = c.need, thing = c.thing }) or "")
      fs:SetTextColor(unpack((grey and C.muted) or (c.have >= c.need and C.green) or C.ivory))
      Put(fs)
    end
    if m.you and waiting then
      r.wait:SetText(waiting)
      Put(r.wait)
    end
    if k < #members then y = y + P.GAP end
  end
  return y
end

function P.Place()
  local card, drawer = ns.guideCard, ns.Drawer
  local side = drawer.Side(card)
  local top = P.TAB_TOP + (drawer.tab:IsShown() and drawer.TAB_H + P.TAB_GAP or 0)
  local slid = (1 - P.out) * P.W
  local down = drawer.box:IsShown() and -((drawer.box:GetHeight() or 0) + P.TAB_GAP) or 0
  tab:ClearAllPoints()
  box:ClearAllPoints()
  if side == "right" then
    tab:SetPoint("TOPLEFT", card, "TOPRIGHT", -1, -top)
    tab.arrow:SetTexCoord(0, 1, 0, 1)
    box:SetPoint("TOPLEFT", card, "TOPRIGHT", P.TAB_W - 2 - slid, down)
  else
    tab:SetPoint("TOPRIGHT", card, "TOPLEFT", 1, -top)
    tab.arrow:SetTexCoord(1, 0, 0, 1)
    box:SetPoint("TOPRIGHT", card, "TOPLEFT", -(P.TAB_W - 2) + slid, down)
  end
  if card.GetFrameLevel then box:SetFrameLevel(math.max(0, (card:GetFrameLevel() or 1) - 1)) end
  box:SetAlpha(math.min(1, P.out * 1.5))
end

function P.Title()
  local K = ns.GroupChat
  local sync = K.Record()
  local owner = sync and type(sync.owner) == "string" and sync.owner or nil
  if not owner then return ns.Word("game.group-panel.title") end
  if owner == K.Me() then return ns.Word("game.group-panel.title.you") end
  return ns.Word("game.group-panel.title.held", { who = K.NameOf(owner) })
end

function P.Render()
  local card, K = ns.guideCard, ns.GroupChat
  local shown = card and card:IsShown() or false
  local members = shown and K.PanelMembers() or {}
  local count = #members > 1 and #members or nil
  local join = (#members == 0) and K.Joinable() or nil
  local joinPlan = join and join.plan or nil
  if joinPlan ~= P.joinSeen then
    P.joinSeen = joinPlan
    if joinPlan then return P.Notice() end
  end
  if join and shown then
    local names = {}
    for _, n in ipairs(type(join.names) == "table" and join.names or {}) do names[#names + 1] = K.Short(n) end
    members = { { name = ns.Word("game.group-panel.join.name"), join = names, plan = join.plan, status = "outside",
                  counts = {} } }
  elseif not count then
    members = {}
  end
  local on = shown and (count ~= nil or join ~= nil or K.offer ~= nil or K.making ~= nil)
  tab:SetShown(on)
  tab.count:SetText(count and tostring(count) or "")
  local open = on and P.Open()
  box.title:SetText(P.Title())
  local y = P.Lay(members)
  local head = (box.title:GetStringHeight() or 14) + 6
  box:SetHeight(math.min(P.MOST_H, y + head + 2 * P.PAD))
  box.scroll:Fit(y + 2)
  if open and not box:IsShown() then P.out = 0; box:Show() end
  if not open then box:Hide(); P.out = 0 end
  if on then P.Place() end
end
ns.On("QUEST_LOG_UPDATE", function() if tab:IsShown() then P.Render() end end)
ns.OnTick(box, ns.Word("game.group-panel.name"), nil, function(_, dt)
  if P.out >= 1 then return end
  P.out = math.min(1, P.out + dt / P.SLIDE)
  P.Place()
end)
if ns.OnGuide then ns.OnGuide(function() pcall(P.Render) end) end

ns.cardNeighbours = ns.cardNeighbours or {}
table.insert(ns.cardNeighbours, tab)
table.insert(ns.cardNeighbours, box)

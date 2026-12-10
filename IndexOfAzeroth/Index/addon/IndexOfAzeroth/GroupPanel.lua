-- The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
local ADDON, ns = ...

local UI = ns.UI
local C = UI.C

local P = { W = 250, PAD = 8, TAB_W = 14, TAB_H = 44, TAB_TOP = 12, TAB_GAP = 4, MOST_H = 360, SLIDE = 0.2,
            GAP = 8, LINE_GAP = 2, out = 0 }
ns.GroupPanel = P

local STATUS = {
  online = { ns.Word("game.group-panel.status.online"), C.green }, busy = { ns.Word("game.group-panel.status.busy"), C.yellow },
  away = { ns.Word("game.group-panel.status.away"), C.cyan }, offline = { ns.Word("game.group-panel.status.offline"), C.muted },
  left = { ns.Word("game.group-panel.status.left"), C.muted },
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
  GameTooltip:Show()
end)
tab:SetScript("OnLeave", function() GameTooltip:Hide() end)
P.tab = tab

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
  local r = { name = UI.Text(child, "GameFontNormal", C.ivory), status = UI.Text(child, "GameFontNormalSmall", C.green, "RIGHT"),
              step = UI.Text(child, "GameFontHighlightSmall", C.ivory), counts = {},
              wait = UI.Text(child, "GameFontNormalSmall", C.yellow) }
  r.name:SetWordWrap(false)
  r.status:SetWordWrap(false)
  P.rows[k] = r
  return r
end
local function CountLine(r, i)
  if not r.counts[i] then r.counts[i] = UI.Text(box.scroll.child, "GameFontHighlightSmall", C.ivory) end
  return r.counts[i]
end

function P.Lay(members)
  local width, y = P.W - 2 * P.PAD - 6, 0
  for _, r in pairs(P.rows) do
    r.name:Hide(); r.status:Hide(); r.step:Hide(); r.wait:Hide()
    for _, c in ipairs(r.counts) do c:Hide() end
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
    local status = STATUS[m.gone or m.status] or STATUS.online
    r.status:SetText(status[1] or "")
    r.status:SetTextColor(unpack(status[2]))
    r.status:ClearAllPoints()
    r.status:SetPoint("TOPRIGHT", box.scroll.child, "TOPLEFT", width, -y - 1)
    r.status:Show()
    local mine = m.you and (" " .. ns.Word("game.group-panel.you")) or ""
    r.name:SetText(m.name .. mine)
    r.name:SetTextColor(unpack(grey and C.muted or UI.ClassColour(m.class)))
    r.name:ClearAllPoints()
    r.name:SetPoint("TOPLEFT", box.scroll.child, "TOPLEFT", 0, -y)
    r.name:SetWidth(width - (r.status:GetStringWidth() or 40) - 6)
    r.name:Show()
    y = y + (r.name:GetStringHeight() or 14) + P.LINE_GAP
    r.step:SetText(m.step or ns.Word("game.group-panel.no-step"))
    r.step:SetTextColor(unpack(grey and C.muted or C.ivory))
    Put(r.step)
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

function P.Render()
  local card = ns.guideCard
  local members = (card and card:IsShown()) and ns.GroupChat.PanelMembers() or {}
  local on = #members > 1
  tab:SetShown(on)
  tab.count:SetText(on and tostring(#members) or "")
  local open = on and P.Open()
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

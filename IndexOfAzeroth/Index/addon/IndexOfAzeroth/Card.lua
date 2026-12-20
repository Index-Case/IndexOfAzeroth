-- The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
local ADDON, ns = ...

local UI = ns.UI
local WHITE, C, Skin, Box, Text = UI.WHITE, UI.C, UI.Skin, UI.Box, UI.Text
local FlatButton, Scroller, Circle = UI.FlatButton, UI.Scroller, UI.Circle
local Plain, Call = ns.Plain, ns.Call
local G = ns.GUIDE
local function Epic() return ns.GuideInfo() or (ns.PastedGuide and ns.PastedGuide()) end
local CARD_W, CARD_PAD, HEAD_H = 300, 10, 40
local ICON = "Interface\\AddOns\\IndexOfAzeroth\\Media\\icon"
local KIND_ICON = {
  P = "Interface\\GossipFrame\\AvailableQuestIcon", T = "Interface\\GossipFrame\\ActiveQuestIcon",
  O = "Interface\\Cursor\\Attack", D = "Interface\\TargetingFrame\\UI-TargetingFrame-Skull",
}
local SKULL, DOOR = KIND_ICON.D, "Interface\\AddOns\\IndexOfAzeroth\\Media\\compass_dungeon"
local TALK_ICON = "Interface\\GossipFrame\\GossipGossipIcon"
local OBJECTIVE_ICON = { kill = "Interface\\Cursor\\Attack", loot = "Interface\\Icons\\INV_Misc_Bag_12",
  grab = "Interface\\Cursor\\OpenHand", use = "Interface\\Cursor\\Interact", talk = "Interface\\GossipFrame\\GossipGossipIcon",
  heal = "Interface\\Cursor\\Cast", event = "Interface\\Cursor\\QuestInteract",
  explore = "Interface\\Cursor\\Directions", escort = "Interface\\GossipFrame\\BattleMasterGossipIcon",
  buy = "Interface\\GossipFrame\\VendorGossipIcon", pickpocket = "Interface\\Icons\\INV_Misc_Bag_11" }
local ERRAND_ICON = { train = "Interface\\GossipFrame\\TrainerGossipIcon", repair = "Interface\\GossipFrame\\BankerGossipIcon",
  sell = "Interface\\GossipFrame\\BankerGossipIcon", restock = "Interface\\GossipFrame\\VendorGossipIcon",
  bind = "Interface\\Minimap\\Tracking\\Innkeeper", flightpath = "Interface\\GossipFrame\\TaxiGossipIcon",
  learn = "Interface\\GossipFrame\\TrainerGossipIcon", supplies = "Interface\\GossipFrame\\VendorGossipIcon",
  craft = "Interface\\GossipFrame\\TrainerGossipIcon", camp = "Interface\\Minimap\\Tracking\\Food",
  wall = "Interface\\DialogFrame\\UI-Dialog-Icon-AlertNew", farm = "Interface\\Cursor\\Attack",
  drop = "Interface\\GossipFrame\\IncompleteQuestIcon" }
local function ItemIcon(s)
  if not (s.it and (s.ic == "grab" or s.ic == "loot" or s.what == "farm")) then return nil end
  return Plain(Call(C_Item and C_Item.GetItemIconByID, s.it)) or Plain(Call(GetItemIcon, s.it))
end
local function StepIcon(s)
  return (s.kind == "S" and (ItemIcon(s) or ERRAND_ICON[s.what])) or (s.kind == "O" and (ItemIcon(s) or OBJECTIVE_ICON[s.ic]))
    or (s.kind == "P" and s.rn and s.rn[1] == "offer" and TALK_ICON) or KIND_ICON[s.kind] or ICON
end
local STAGES = { { "prep", ns.Word("game.card.stage.prep") }, { "travel", ns.Word("game.card.stage.travel") },
                 { "inside", ns.Word("game.card.stage.inside") }, { "turnin", ns.Word("game.card.stage.turnin") } }
local RING_SEGMENTS, RING_R = 28, 14
local BRONZE_DARK = { 0.35, 0.25, 0.12 }
local TOAST_SECONDS, OBJECTIVES_MOST, LIST_ROW = 4, 4, 18
local STATE_COLOR = { [G.TODO] = C.ivory, [G.DONE] = C.muted, [G.SKIPPED] = C.muted, [G.BLOCKED] = C.red, [G.PARKED] = C.cyan }
local HOLD_WORD = { [G.BLOCKED] = "Blocked", [G.PARKED] = "Parked", [G.SKIPPED] = "Skipped" }
local LIST_TICK, LIST_ARROW = "Interface\\Buttons\\UI-CheckBox-Check", "Interface\\ChatFrame\\ChatFrameExpandArrow"
local function ListHold(s, state, level)
  if state == G.WAIT then
    if (s.kind == "P" or s.kind == "S") and (s.min or 0) > level then return "Level " .. s.min, C.yellow end
    return nil, C.ivory
  end
  return HOLD_WORD[state], STATE_COLOR[state] or C.ivory
end

local CARD_X, CARD_Y = -60, -200
local card = Box(UIParent, C.bg, C.edge, "MEDIUM")
card:SetSize(CARD_W, 120)
card:SetPoint("TOPRIGHT", UIParent, "TOPRIGHT", CARD_X, CARD_Y)
card:SetMovable(true)
card:SetClampedToScreen(true)
card:EnableMouse(true)
card:Hide()
ns.guideCard = card

local cardHead = CreateFrame("Frame", nil, card)
cardHead:SetPoint("TOPLEFT", 1, -1)
cardHead:SetPoint("TOPRIGHT", -1, -1)
cardHead:SetHeight(HEAD_H)
cardHead:EnableMouse(true)
cardHead:RegisterForDrag("LeftButton")
cardHead:SetScript("OnDragStart", function() if not InCombatLockdown() then card:StartMoving() end end)
cardHead:SetScript("OnDragStop", function()
  card:StopMovingOrSizing()
  local left, top = card:GetLeft(), card:GetTop()
  if not (left and top) then return end
  card:ClearAllPoints()
  card:SetPoint("TOPLEFT", UIParent, "BOTTOMLEFT", left, top)
  ns.GuideSaved().pos = { "TOPLEFT", "BOTTOMLEFT", left, top }
  if ns.PlaceGuideKeys then ns.PlaceGuideKeys() end
end)

local WIDE_MOST = 600
local grip = CreateFrame("Button", nil, card)
grip:SetSize(16, 16)
grip:SetPoint("BOTTOMRIGHT", -2, 2)
grip:SetFrameLevel(card:GetFrameLevel() + 10)
grip:SetNormalTexture("Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Up")
grip:SetHighlightTexture("Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Highlight")
grip:SetPushedTexture("Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Down")
ns.guideGrip = grip
local size = { w = CARD_W, h = nil, shown = 0 }
local function CardSize(w, h)
  local tall = Plain(Call(UIParent.GetHeight, UIParent))
  size.w = math.max(CARD_W, math.min(WIDE_MOST, math.floor((tonumber(w) or CARD_W) + 0.5)))
  size.h = tonumber(h) and math.max(0, math.min(tall or h, math.floor(h + 0.5))) or nil
  if ns.CardRender then ns.CardRender() end
end
ns.GuideCardSize = CardSize
local Cursor = UI.Cursor
grip:SetScript("OnMouseDown", function(self)
  if InCombatLockdown() then return end
  local x, y = Cursor()
  local left, top = Plain(Call(card.GetLeft, card)), Plain(Call(card.GetTop, card))
  local high = Plain(Call(card.GetHeight, card))
  if not (x and left and top and high) then return end
  card:ClearAllPoints()
  card:SetPoint("TOPLEFT", UIParent, "BOTTOMLEFT", left, top)
  self.from, self.was = { x, y }, { size.w, high }
end)
ns.OnTick(grip, "the card's size grip", nil, function(self)
  if not self.from then return end
  local x, y = Cursor()
  if not x then return end
  local w, h = self.was[1] + (x - self.from[1]), self.was[2] - (y - self.from[2])
  if w ~= self.at or h ~= self.atH then
    self.at, self.atH = w, h
    CardSize(w, h)
  end
end)
grip:SetScript("OnMouseUp", function(self)
  if not self.from then return end
  self.from, self.at, self.atH = nil, nil, nil
  if size.h and size.h <= size.shown then size.h = nil end
  ns.GuideSaved().size = (size.w ~= CARD_W or size.h) and { w = size.w, h = size.h } or nil
  ns.CardRender()
  local left, top = Plain(Call(card.GetLeft, card)), Plain(Call(card.GetTop, card))
  if left and top then ns.GuideSaved().pos = { "TOPLEFT", "BOTTOMLEFT", left, top } end
  if ns.PlaceGuideKeys then ns.PlaceGuideKeys() end
end)

local ring = CreateFrame("Frame", nil, cardHead)
ring:SetSize(32, 32)
ring:SetPoint("LEFT", 6, 0)
local ringIcon = ring:CreateTexture(nil, "ARTWORK")
ringIcon:SetSize(24, 24)
ringIcon:SetPoint("CENTER")
ringIcon:SetTexture(ICON)
local ringLines = Circle(ring, RING_SEGMENTS, RING_R, 2)
local function SetRing(share)
  local lit = math.floor(share * RING_SEGMENTS + 0.5)
  for k, line in ipairs(ringLines) do
    local c = k <= lit and C.gold or BRONZE_DARK
    line:SetColorTexture(c[1], c[2], c[3], 1)
  end
end

local folded, combatFolded, listFor = false, false, nil
local ui = {}

do
  local path = "Interface\\AddOns\\IndexOfAzeroth\\Media\\guide-"
  local art = {
    { "TOPLEFT", "top-left", { "a", 1516, 1603 }, { "b", 1326, 1564 }, { "c", 969, 812 } },
    { "TOPRIGHT", "top-right", { "a", 1698, 1232 }, { "b", 1166, 920 }, { "c", 1407, 1738 } },
    { "BOTTOMLEFT", "bottom-left", { "a", 1208, 628 }, { "b", 1166, 1483 }, { "c", 1011, 1415 } },
    { "BOTTOMRIGHT", "bottom-right", { "a", 1034, 2245 }, { "b", 785, 960 }, { "c", 1816, 1825 } },
  }
  local frame = card:CreateTexture(nil, "BACKGROUND", nil, 1)
  frame:SetPoint("TOPLEFT", card, "TOPLEFT", 1, -1)
  frame:SetPoint("BOTTOMRIGHT", card, "BOTTOMRIGHT", -1, 1)
  frame:SetTexture(path .. "whole-frame.tga")
  local pieces = {}
  for i = 1, 2 do
    local texture = card:CreateTexture(nil, "BACKGROUND", nil, 2)
    texture:SetAlpha(0.30)
    pieces[i] = { texture = texture }
  end

  function ui.ChooseArt()
    frame:SetShown(math.random(2) == 1)
    local first = math.random(4)
    local second = math.random(2) == 1 and (first - 1 + math.random(3)) % 4 + 1
    for i, piece in ipairs(pieces) do
      local corner = art[i == 1 and first or second]
      piece.texture:SetShown(corner ~= nil)
      piece.size = nil
      if corner then
        local anchor, size = corner[1], corner[2 + math.random(3)]
        piece.size = size
        piece.texture:ClearAllPoints()
        piece.texture:SetPoint(anchor, card, anchor, anchor:find("LEFT") and 1 or -1, anchor:find("TOP") and -1 or 1)
        piece.texture:SetTexture(path .. corner[2] .. "-" .. size[1] .. ".tga")
      end
    end
  end

  function ui.SizeArt()
    local scale = math.min((card:GetWidth() - 2) / 3000, (card:GetHeight() - 2) / 3840)
    for _, piece in ipairs(pieces) do
      if piece.size then piece.texture:SetSize(piece.size[2] * scale, piece.size[3] * scale) end
    end
  end
end
ns.guideUI, ui.CARD_W, ui.CARD_X, ui.CARD_Y = ui, CARD_W, CARD_X, CARD_Y
ui.lines = {}
function ui.Line(parent, font, color)
  local fs = UI.Line.New(parent, font, color)
  ui.lines[#ui.lines + 1] = fs
  return fs
end
function ui.Span(fs, at, on, x, y, right, rightX)
  fs.box:ClearAllPoints()
  fs.box:SetPoint("TOPLEFT", on, at, x, y)
  fs.box:SetPoint("RIGHT", right, "RIGHT", rightX, 0)
  UI.Line.Fit(fs)
end

local cardTitle = ui.Line(cardHead, "GameFontHighlight", C.ivory)
ui.Span(cardTitle, "TOPRIGHT", ring, 6, 0, cardHead, -114)
local cardSub = ui.Line(cardHead, "GameFontDisableSmall", C.muted)
ui.Span(cardSub, "BOTTOMLEFT", cardTitle.box, 0, -2, cardHead, -8)
ns.guideCardSub = cardSub

ui.rules, ui.RULE_W, ui.RULE_ALPHA = {}, 220, 0.7
function ui.NewRule(parent)
  local e, halves = C.edge, {}
  for k = 1, 2 do
    local t = parent:CreateTexture(nil, "ARTWORK")
    t:SetSize(ui.RULE_W / 2, 1)
    t:SetColorTexture(1, 1, 1, 1)
    local mid, ends = CreateColor(e[1], e[2], e[3], ui.RULE_ALPHA), CreateColor(e[1], e[2], e[3], 0)
    if not pcall(t.SetGradient, t, "HORIZONTAL", k == 1 and ends or mid, k == 1 and mid or ends) then
      t:SetColorTexture(e[1], e[2], e[3], ui.RULE_ALPHA / 2)
    end
    halves[k] = t
  end
  return halves
end
function ui.PlaceRule(r, on, y)
  r[1]:ClearAllPoints(); r[1]:SetPoint("TOPRIGHT", on, "TOP", 0, -y); r[1]:Show()
  r[2]:ClearAllPoints(); r[2]:SetPoint("TOPLEFT", on, "TOP", 0, -y); r[2]:Show()
end

ui.WARN_ART, ui.Icon = UI.WARN_ART, UI.Icon
ns.GuideIcon, ns.guideWarnArt = ui.Icon, ui.WARN_ART
ns.GuideStepIcon = StepIcon
local foldButton = FlatButton(cardHead, "-", 20, function() folded = not folded; ui.Render() end)
foldButton:SetSize(20, 20)
foldButton:SetPoint("TOPRIGHT", -28, -6)
local closeButton = FlatButton(cardHead, "x", 20, function() ns.GuideStop() end)
closeButton:SetSize(20, 20)
closeButton:SetPoint("TOPRIGHT", -6, -6)
closeButton:HookScript("OnEnter", function(self)
  GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
  GameTooltip:AddLine("Stop the quest epic, here and on the page")
  GameTooltip:Show()
end)
closeButton:HookScript("OnLeave", function() GameTooltip:Hide() end)
do
  local b = CreateFrame("Button", nil, cardHead, "BackdropTemplate")
  b:SetSize(20, 20)
  b:SetPoint("TOPRIGHT", -50, -6)
  Skin(b, C.row, C.edge)
  local cog = b:CreateTexture(nil, "ARTWORK")
  cog:SetPoint("TOPLEFT", 2, -2)
  cog:SetPoint("BOTTOMRIGHT", -2, 2)
  cog:SetTexture("Interface\\Icons\\INV_Misc_Gear_01")
  cog:SetTexCoord(0.08, 0.92, 0.08, 0.92)
  local lit = b:CreateTexture(nil, "HIGHLIGHT")
  lit:SetAllPoints(cog)
  lit:SetColorTexture(C.gold[1], C.gold[2], C.gold[3], 0.2)
  b:SetScript("OnClick", function() if ns.ToggleOptions then ns.ToggleOptions() end end)
  b:SetScript("OnEnter", function(self)
    GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
    GameTooltip:AddLine("Options")
    GameTooltip:Show()
  end)
  b:SetScript("OnLeave", function() GameTooltip:Hide() end)
  ns.cardOptionsButton = b
end

do
  local b = Skin(CreateFrame("Button", nil, cardHead, "BackdropTemplate"), C.row, C.edge)
  b:SetSize(36, 20)
  b:SetPoint("RIGHT", ns.cardOptionsButton, "LEFT", -2, 0)
  local mount = b:CreateTexture(nil, "ARTWORK")
  mount:SetPoint("LEFT", 2, 0)
  mount:SetSize(16, 16)
  mount:SetTexCoord(0.08, 0.92, 0.08, 0.92)
  local repeatMark = CreateFrame("Frame", nil, b)
  repeatMark:SetSize(13, 12)
  repeatMark:SetPoint("RIGHT", -3, 0)
  for _, flip in ipairs({ false, true }) do
    local function bar(x, y, w, h)
      local t = repeatMark:CreateTexture(nil, "ARTWORK")
      t:SetSize(w, h)
      t:SetPoint("TOPLEFT", flip and 13 - x - w or x, -(flip and 12 - y - h or y))
      t:SetColorTexture(C.cyan[1], C.cyan[2], C.cyan[3], 1)
    end
    bar(1, 2, 10, 2)
    bar(0, 3, 2, 3)
    bar(9, 0, 1, 6)
    bar(10, 1, 1, 4)
    bar(11, 2, 1, 2)
  end
  local off = Text(b, "GameFontDisableSmall", C.muted)
  off:SetPoint("CENTER", repeatMark)
  off:SetText("x")
  local lit = b:CreateTexture(nil, "HIGHLIGHT")
  lit:SetAllPoints()
  lit:SetColorTexture(C.gold[1], C.gold[2], C.gold[3], 0.18)
  local function Refresh()
    local on = ns.Options().general.flights
    local faction = Plain(Call(UnitFactionGroup, "player"))
    mount:SetTexture(faction == "Horde" and 132268 or faction == "Alliance" and 132239 or "Interface\\GossipFrame\\TaxiGossipIcon")
    mount:SetDesaturated(not on)
    UI.Tint(b, on and C.rowOn or C.row, on and C.cyan or C.edge)
    if on then repeatMark:Show(); off:Hide() else repeatMark:Hide(); off:Show() end
  end
  local function Tip()
    local on = ns.Options().general.flights
    GameTooltip:SetOwner(b, "ANCHOR_BOTTOM")
    GameTooltip:AddLine(on and "Auto flight is on" or "Auto flight is off")
    GameTooltip:AddLine(on and "Click to turn off auto flight." or "Click to turn on auto flight.", 1, 1, 1)
    if on then
      GameTooltip:AddLine("Hold Shift at the flight master to choose this flight yourself.", 0.8, 0.8, 0.8, true)
    else
      GameTooltip:AddLine("The guide marks the destination. You choose the flight.", 0.8, 0.8, 0.8, true)
    end
    GameTooltip:Show()
  end
  b:SetScript("OnEnter", Tip)
  b:SetScript("OnLeave", function() GameTooltip:Hide() end)
  b:SetScript("OnClick", function()
    local general = ns.Options().general
    general.flights = not general.flights
    ns.OptionsChanged()
    Tip()
  end)
  b:SetScript("OnShow", Refresh)
  ns.OnOptions(Refresh)
  ns.On("PLAYER_LOGIN", Refresh)
  ns.cardFlightButton = b
  b.repeatMark, b.mount = repeatMark, mount
end

local STAGE_TICK, STAGE_H, STAGE_TICK_W = "Interface\\Buttons\\UI-CheckBox-Check", 14, 10
local stageRow = CreateFrame("Frame", nil, card)
stageRow:SetPoint("TOPLEFT", cardHead, "BOTTOMLEFT", CARD_PAD - 1, -2)
stageRow:SetHeight(STAGE_H)
local stageParts = {}
for k, st in ipairs(STAGES) do
  local key = st[1]
  local label = Text(stageRow, "GameFontDisableSmall", C.muted)
  label:SetWordWrap(false)
  label:SetText(st[2]:upper())
  local tick = stageRow:CreateTexture(nil, "ARTWORK")
  tick:SetSize(STAGE_TICK_W, STAGE_TICK_W)
  tick:SetTexture(STAGE_TICK)
  tick:SetVertexColor(C.green[1], C.green[2], C.green[3])
  local rule = k < #STAGES and stageRow:CreateTexture(nil, "ARTWORK") or nil
  if rule then
    rule:SetColorTexture(C.edge[1], C.edge[2], C.edge[3], 0.8)
    rule:SetHeight(1)
  end
  stageParts[k] = { key = key, label = label, tick = tick, rule = rule }
end
function ui.BodyW() return size.w - 2 * CARD_PAD end

local cardBody = CreateFrame("Frame", nil, card)
cardBody:SetPoint("TOPLEFT", stageRow, "BOTTOMLEFT", 0, -6)
cardBody:SetSize(CARD_W - 2 * CARD_PAD, 10)
ui.headRule = ui.NewRule(cardBody)
function ui.Stages(g, open)
  local staged = ns.GuideStaged(g) ~= nil
  stageRow:SetShown(open and staged)
  cardBody:ClearAllPoints()
  local drop = staged and (STAGE_H + 8) or 11
  cardBody:SetPoint("TOPLEFT", cardHead, "BOTTOMLEFT", CARD_PAD - 1, -drop)
  if staged then ui.headRule[1]:Hide(); ui.headRule[2]:Hide() else ui.PlaceRule(ui.headRule, cardBody, -5) end
  ui.faceDrop = 1 + HEAD_H + drop
  return drop
end
local FACE = 44
ui.FACE, ui.FACE_IN, ui.faceDrop = FACE, CARD_PAD, 1 + HEAD_H + 11
local face = CreateFrame("Frame", nil, cardBody)
face:SetSize(FACE, FACE)
face:SetPoint("TOPRIGHT", cardBody, "TOPRIGHT", 0, 0)
face.tex = face:CreateTexture(nil, "ARTWORK")
face.tex:SetPoint("TOPLEFT", 3, -3)
face.tex:SetPoint("BOTTOMRIGHT", -3, 3)
for _, line in ipairs(Circle(face, 32, FACE / 2 - 1, 2)) do line:SetColorTexture(C.gold[1], C.gold[2], C.gold[3], 1) end
face:Hide()
ns.guideFace = face
local parts = { stages = stageRow, rules = ui.rules, headRule = ui.headRule }
ns.guideCardParts = parts
ui.NOW_ICON, ui.NOW_X, ui.NOW_LINES = 20, 24, 3
parts.kind = cardBody:CreateTexture(nil, "ARTWORK")
parts.kind:SetSize(ui.NOW_ICON, ui.NOW_ICON)
parts.name = Text(cardBody, "GameFontNormalLarge", C.gold)
if parts.name.SetMaxLines then parts.name:SetMaxLines(ui.NOW_LINES) end
parts.forQuest = Text(cardBody, "GameFontHighlightSmall", C.ivory)
ui.NESTED_SIZE = 28
parts.nestedMark = cardBody:CreateTexture(nil, "ARTWORK")
parts.nestedMark:SetSize(ui.NESTED_SIZE, ui.NESTED_SIZE)
parts.nestedMark:Hide()
parts.nestedShort = Text(cardBody, "GameFontNormal", C.gold)
parts.nestedLong = Text(cardBody, "GameFontHighlightSmall", C.ivory)
parts.who = Text(cardBody, "GameFontHighlight", C.ivory)
parts.who:Hide()
parts.money = ui.Line(cardBody, "GameFontHighlightSmall", C.ivory)
parts.where = Text(cardBody, "GameFontHighlightSmall", C.cyan)
parts.autoFly = UI.AutoFlyMark(cardBody, C.cyan)
parts.why = Text(cardBody, "GameFontHighlightSmall", C.yellow)
parts.reason = Text(cardBody, "GameFontHighlightSmall", C.cyan)
parts.reasonRing = CreateFrame("Frame", nil, cardBody)
parts.reasonRing:SetSize(9, 9)
for _, line in ipairs(Circle(parts.reasonRing, 12, 3.5, 1.5)) do line:SetColorTexture(C.edge[1], C.edge[2], C.edge[3], 1) end
ui.FLASH = 3
parts.flash = CreateFrame("Frame", nil, cardBody, "BackdropTemplate")
parts.flash:SetBackdrop({ edgeFile = WHITE, edgeSize = 1 })
parts.flash:SetBackdropBorderColor(C.edge[1], C.edge[2], C.edge[3], 1)
parts.flash:Hide()
parts.nextLabel = Text(cardBody, "GameFontDisableSmall", C.muted)
parts.nextLabel:SetText(ns.Word("game.card.then"):upper())
parts.hereLabel = Text(cardBody, "GameFontDisableSmall", C.muted)
parts.hereLabel:SetText(ns.Word("game.card.here"):upper())
local CLASS_HEX = { [1] = "c79c6e", [2] = "f58cba", [3] = "abd473", [4] = "fff569", [5] = "ffffff", [7] = "0070de",
                    [8] = "69ccf0", [9] = "9482c9", [11] = "ff7d0a" }
parts.partyLabel = Text(cardBody, "GameFontDisableSmall", C.muted)
parts.partyLabel:SetText("PARTY")
parts.party = Text(cardBody, "GameFontHighlightSmall", C.ivory)
parts.door = Text(cardBody, "GameFontHighlightSmall", C.cyan)
parts.next = Text(cardBody, "GameFontHighlightSmall", C.ivory)
parts.next2 = Text(cardBody, "GameFontHighlightSmall", C.ivory)
parts.nextAt = ui.Line(cardBody, "GameFontDisableSmall", C.muted)
parts.next2At = ui.Line(cardBody, "GameFontDisableSmall", C.muted)
local objRows = {}
ns.guideObjRows = objRows
local function ObjBadge(parent)
  local b = CreateFrame("Frame", nil, parent, "BackdropTemplate")
  b:SetSize(56, 14)
  b:SetBackdrop({ bgFile = WHITE, edgeFile = WHITE, edgeSize = 1 })
  b:SetBackdropBorderColor(0, 0, 0, 1)
  b.text = b:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
  b.text:SetPoint("CENTER")
  b.text:SetTextColor(0.06, 0.06, 0.06)
  return b
end
local function ObjBar(parent)
  local bar = CreateFrame("StatusBar", nil, parent)
  bar:SetStatusBarTexture(WHITE)
  bar:SetStatusBarColor(C.gold[1], C.gold[2], C.gold[3], 1)
  bar:SetSize(CARD_W - 2 * CARD_PAD, 4)
  bar.spans = true
  local bg = bar:CreateTexture(nil, "BACKGROUND")
  bg:SetAllPoints()
  bg:SetColorTexture(C.dim[1], C.dim[2], C.dim[3], 1)
  return bar
end
local function SayBadge(badge, words, c)
  badge.text:SetText(words or "")
  badge:SetBackdropColor(c[1], c[2], c[3], 0.95)
  badge:SetWidth(math.max(40, (badge.text:GetStringWidth() or 40) + 10))
  badge:SetShown(words ~= nil)
end
local function BadgeRow(parent)
  local fs = ui.Line(parent, "GameFontHighlightSmall", C.ivory)
  fs.badge = ObjBadge(parent)
  UI.Line.Beside(fs, fs.badge, "BOTTOMRIGHT", -1)
  return fs
end
local function ShowObjective(badge, bar, o, c)
  SayBadge(badge, ns.ObjectiveLeft(o), c)
  local finished = Plain(o.finished)
  local fill = finished and C.green or c
  bar:SetStatusBarColor(fill[1], fill[2], fill[3], 1)
  local need = math.max(1, Plain(o.numRequired) or 1)
  bar:SetMinMaxValues(0, need)
  bar:SetValue(math.min(need, Plain(o.numFulfilled) or (finished and need or 0)))
end
local function ObjRow(k)
  if objRows[k] then return objRows[k] end
  local text = BadgeRow(cardBody)
  local r = { text = text, left = text.badge, bar = ObjBar(cardBody) }
  objRows[k] = r
  return r
end

local bossRows = {}
ns.guideBossRows = bossRows
local function BossRow(k)
  if bossRows[k] then return bossRows[k] end
  local r = { dot = cardBody:CreateTexture(nil, "ARTWORK"), name = Text(cardBody, "GameFontHighlight", C.ivory),
              quests = Text(cardBody, "GameFontHighlightSmall", C.muted) }
  r.dot:SetSize(8, 8)
  bossRows[k] = r
  return r
end

local function BossTrack(g, s)
  local run, here = ns.RunState()
  local d = ns.DungeonByKey and ns.DungeonByKey[g.key]
  if s.kind ~= "D" or not s.bosses or not here then return nil end
  if here.key ~= g.key and not (d and d.instance == here.instance) then return nil end
  local out, found = {}, false
  for _, b in ipairs(s.bosses) do
    local down = ns.RunKilledByName(run, here, b.n)
    out[#out + 1] = { name = b.n, quests = b.q, down = down, now = not down and not found, face = b.f }
    found = found or not down
  end
  return out
end

ns.GuideBossTrack = BossTrack

local function FaceOf(g, s)
  if s.kind ~= "D" then return s.face end
  local track = BossTrack(g, s)
  if track then
    for _, b in ipairs(track) do if b.now then return b.face end end
    return nil
  end
  local last = nil
  for _, b in ipairs(s.bosses or {}) do if b.q then last = b.f end end
  return last or (s.bosses and #s.bosses > 0 and s.bosses[#s.bosses].f) or nil
end

ns.GuideFace = FaceOf

function ui.ToggleList(owner)
  listFor = listFor ~= owner and owner or nil
  ui.Render()
  if ns.SideWindowsRender then ns.SideWindowsRender() end
end
local stepsButton = FlatButton(cardBody, "Steps", 88, function() ui.ToggleList("card") end)
local parkButton = FlatButton(cardBody, "Park", 88, function()
  local g = ns.GuideInfo()
  if g and g.cur then ns.GuidePark(g.cur) end
end)
local shareButton = FlatButton(cardBody, "Share", 88, function() ns.GuideShareNext() end)
ui.skipButton = FlatButton(cardBody, "Skip", 88, function()
  local g = ns.GuideInfo()
  if g and g.cur then ns.GuideSkip(g.cur) end
end)
ui.laterButton = FlatButton(cardBody, ns.Rules.Say("later"), 88, function()
  local g = ns.GuideInfo()
  if g and g.cur then ns.Arbiter.Later(g.cur) end
end)

ui.INSTEAD_WORDS = {
  instead = { "both.wall.instead", "both.wall.instead" },
  ["instead.tip"] = { "both.wall.instead.tip", "both.wall.instead.tip.skill" },
  questing = { "both.wall.questing", "both.wall.questing.skill" },
  ["questing.detail"] = { "both.wall.questing.detail", "both.wall.questing.detail.skill" },
  grind = { "both.wall.grind", "both.wall.grind" },
  ["grind.tip"] = { "both.wall.grind.tip", "both.wall.grind.tip.skill" },
}
function ui.InsteadWord(key, short, step)
  return ns.Word(ui.INSTEAD_WORDS[key][short.level and 1 or 2],
    { level = short.level, skill = short.skill, rank = short.rank, step = step and step.text or "" })
end
local function InsteadTip(self)
  local g, I = ns.GuideInfo(), ns.GuideInstead
  local p = I and I.Pick()
  local short, step
  if p then
    short = p
  else
    local wall
    wall, short = I.Offer()
    step = wall and g.steps[wall]
  end
  if not short then return end
  GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
  GameTooltip:AddLine(ui.InsteadWord(p and "grind" or "instead", short), C.gold[1], C.gold[2], C.gold[3])
  GameTooltip:AddLine(ui.InsteadWord(p and "grind.tip" or "instead.tip", short, step), C.ivory[1], C.ivory[2], C.ivory[3], true)
  GameTooltip:Show()
end
ui.insteadButton = FlatButton(cardBody, ns.Word("both.wall.instead"), 88, function() ns.GuideInstead.Take() end)
ui.insteadButton:HookScript("OnEnter", InsteadTip)
ui.insteadButton:HookScript("OnLeave", function() GameTooltip:Hide() end)
ui.grindButton = FlatButton(cardBody, ns.Word("both.wall.grind"), 88, function() ns.GuideInstead.Drop() end)
ui.grindButton:HookScript("OnEnter", InsteadTip)
ui.grindButton:HookScript("OnLeave", function() GameTooltip:Hide() end)
ui.insteadButton:Hide(); ui.grindButton:Hide()
ns.guideInsteadButton, ns.guideGrindButton = ui.insteadButton, ui.grindButton

ui.easyButton = FlatButton(cardBody, "Take the easy way", 160, function()
  local g = ns.GuideInfo()
  local s = g and g.cur and g.steps[g.cur]
  if s then ns.GuidePickWay(g.cur, not s.easyPicked) end
end)
ui.easyButton:Hide()
ns.guideEasyButton = ui.easyButton
ui.dareButton = FlatButton(cardBody, ns.Word("both.fall.offer.take"), 160, function()
  local g = ns.GuideInfo()
  local s = g and g.cur and g.steps[g.cur]
  if s then ns.GuidePickWay(g.cur, not s.darePicked and "dare") end
end)
ui.dareButton:Hide()
ns.guideDareButton = ui.dareButton
ui.dareLine = Text(cardBody, "GameFontHighlightSmall", C.ivory)
ui.dareLine:Hide()
function ui.RenderEasy(g, s, i, lay)
  local open = not g.pasted and i == g.cur and ns.GuideEasyOpen()
  if open and s.easy and not s.darePicked then
    ui.easyButton.label:SetText(s.easyPicked and "Take the quick way" or "Take the easy way")
    ui.easyButton:SetWidth(lay.Width())
    lay.Place(ui.easyButton, 22, 4)
  else
    ui.easyButton:Hide()
  end
  local line = open and s.dare and not s.easyPicked and ui.OfferLine(s)
  if not line then return ui.dareButton:Hide(), ui.dareLine:Hide() end
  ui.dareButton.label:SetText(ns.Word(s.darePicked and "both.fall.offer.back" or "both.fall.offer.take"))
  ui.dareButton:SetWidth(lay.Width())
  lay.Place(ui.dareButton, 22, 4)
  ui.dareLine:SetText(line)
  lay.Place(ui.dareLine, nil, 4)
end
function ui.OfferLine(s)
  local worst
  for _, b in ipairs(s.dare or {}) do
    if b.fall and b.fall.kind == "d" and (not worst or (b.fall.health or 0) > (worst.health or 0)) then worst = b.fall end
  end
  if not worst then return nil end
  local spell = worst.spell and worst.spell > 0 and ns.PlainText(Call(C_Spell and C_Spell.GetSpellName, worst.spell)) or nil
  local line = ns.Word("both.fall.offer", { yards = s.dareSaves or 0, health = worst.health or 0 })
  return spell and (line .. " " .. ns.Word("both.fall.offer.cast", { spell = spell })) or line
end

local list = Box(card, C.panel, C.dim)
list:SetHeight(220)
list:SetClampedToScreen(true)
ns.guideList = list
list:Hide()
function ui.PlaceList(owner, from)
  list:SetParent(from)
  list:ClearAllPoints()
  if owner == "card" then
    list:SetPoint("TOPLEFT", card, "BOTTOMLEFT", 0, -2)
    list:SetPoint("TOPRIGHT", card, "BOTTOMRIGHT", 0, -2)
    return
  end
  list:SetWidth(CARD_W)
  local x = from:GetCenter()
  if x and x < UIParent:GetWidth() / 2 then list:SetPoint("TOPLEFT", from, "TOPRIGHT", 2, 0)
  else list:SetPoint("TOPRIGHT", from, "TOPLEFT", -2, 0) end
end
function ui.ShutList(owner)
  if list.owner ~= owner then return end
  list:Hide()
  list.owner = nil
end
local listScroll = Scroller(list)
listScroll:SetPoint("TOPLEFT", 6, -6)
listScroll:SetPoint("BOTTOMRIGHT", -6, 6)
local listRows = {}
ns.guideListRows = listRows
local function ListRow(k)
  if listRows[k] then return listRows[k] end
  local r = CreateFrame("Frame", nil, listScroll.child)
  r:SetHeight(LIST_ROW)
  r:SetPoint("TOPLEFT", 0, -(k - 1) * LIST_ROW)
  r:SetPoint("RIGHT", listScroll.child, "RIGHT", -4, 0)
  r.back = r:CreateTexture(nil, "BACKGROUND")
  r.back:SetAllPoints()
  r.mark = r:CreateTexture(nil, "ARTWORK")
  r.mark:SetSize(12, 12)
  r.mark:SetPoint("LEFT", 2, 0)
  r.mark:SetDesaturated(true)
  r.icon = r:CreateTexture(nil, "ARTWORK")
  r.icon:SetSize(14, 14)
  r.icon:SetPoint("LEFT", 18, 0)
  r.tag = Text(r, "GameFontHighlightSmall", C.ivory)
  r.tag:SetPoint("RIGHT", -4, 0)
  r.text = Text(r, "GameFontHighlightSmall", C.ivory)
  r.text:SetPoint("LEFT", 36, 0)
  r.text:SetPoint("RIGHT", r.tag, "LEFT", -4, 0)
  r.text:SetWordWrap(false)
  r:EnableMouse(true)
  r:SetScript("OnMouseUp", function(self)
    if self.parked then return ns.GuideUnpark(k) end
    if self.aside then
      ui.asidePick = ui.asidePick ~= k and k or nil
      ui.Render()
    end
  end)
  r:SetScript("OnEnter", function(self)
    if not self.parked and not self.detail and not self.aside then return end
    GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
    if self.parked then
      GameTooltip:AddLine("This step is parked and still to do. Click it to put the step back in the guide now, fitted in from the character's spot.")
    elseif self.aside then
      GameTooltip:AddLine(ns.Rules.Line("buttons", "background_row_tip"), 1, 1, 1, true)
    end
    if self.detail then GameTooltip:AddLine(self.detail, 1, 1, 1, true) end
    GameTooltip:Show()
  end)
  r:SetScript("OnLeave", function() GameTooltip:Hide() end)
  listRows[k] = r
  return r
end

local toast = Box(UIParent, C.bg, C.edge, "MEDIUM")
toast:SetHeight(24)
toast:SetPoint("BOTTOMLEFT", card, "TOPLEFT", 0, 4)
toast:SetPoint("BOTTOMRIGHT", card, "TOPRIGHT", 0, 4)
toast:Hide()
local toastEdge = toast:CreateTexture(nil, "ARTWORK")
toastEdge:SetColorTexture(C.gold[1], C.gold[2], C.gold[3], 1)
toastEdge:SetPoint("TOPLEFT")
toastEdge:SetPoint("BOTTOMLEFT")
toastEdge:SetWidth(2)
local toastText = Text(toast, "GameFontHighlightSmall", C.ivory)
toastText:SetPoint("LEFT", 10, 0)
toastText:SetPoint("RIGHT", -8, 0)
toastText:SetWordWrap(false)
ui.toastText = toastText
local toastLeft = 0
local function Toast(text)
  if not card:IsShown() or not ns.Options().card.did then return ns.Print(text) end
  toastText:SetText((text:gsub("^%l", string.upper)))
  toastLeft = TOAST_SECONDS
  toast:SetAlpha(1)
  toast:Show()
end

ui.lfgButton = FlatButton(cardBody, "LFG", 88, function() if ui.lfgFor then Toast(ns.Lfg.Post(ui.lfgFor)) end end)
ui.lfgButton:HookScript("OnEnter", function(self) if ui.lfgFor then ns.Lfg.Tip(self, ui.lfgFor) end end)
ui.lfgButton:HookScript("OnLeave", function() GameTooltip:Hide() end)
ns.guideLfgButton = ui.lfgButton

local function Shown(g)
  if g.cur then return g.steps[g.cur], g.cur end
  for i, s in ipairs(g.steps) do
    if g.state[i] == G.WAIT or g.state[i] == G.BLOCKED then return s, i end
  end
  for i, s in ipairs(g.steps) do
    if g.state[i] == G.PARKED then return s, i end
  end
end
ns.GuideShown = Shown

local function StageFills(g)
  local d = ns.GuideStaged(g)
  local count = { prep = { 0, 0 }, turnin = { 0, 0 } }
  for k = 1, #g.steps do
    local key = (not d or k < d) and "prep" or (k > d and "turnin" or nil)
    if key and g.state[k] ~= G.SKIPPED then
      count[key][2] = count[key][2] + 1
      if g.state[k] == G.DONE then count[key][1] = count[key][1] + 1 end
    end
  end
  local function share(c) return c[2] > 0 and c[1] / c[2] or 0 end
  local out = { prep = share(count.prep), turnin = share(count.turnin), travel = 0, inside = 0 }
  if d then
    local ran = g.state[d] == G.DONE
    out.travel = (ran or Plain(Call(IsInInstance)) or count.turnin[1] > 0) and 1 or 0
    out.inside = ran and 1 or 0
  end
  return out
end
ns.GuideStageFills = StageFills

local function Zone(s) return s.zone and not (ns.BeaconInZone and ns.BeaconInZone(s)) and ("  |  " .. s.zone) or "" end

function ui.ArrowWhere(t, continent, px, py)
  local route = t.route
  local now = route and route:RideNow(continent, px, py)
  if now then return ns.RideNowText(now, route, continent, px, py) end
  if not t.along then return nil end
  local ride = route and route:NextRide()
  if ride then return string.format("%d yd, then %s", t.along, ns.RideText(ride)), true end
  return string.format("%d yd", t.along)
end

local function WhereText(g, s)
  local track = BossTrack(g, s)
  if track then
    local down = 0
    for _, b in ipairs(track) do if b.down then down = down + 1 end end
    return string.format("Inside, %d of %d bosses down", down, #track)
  end
  if ns.Ghost() then return "Your corpse run comes first" end
  if not s.wx then return "The addon has no place on the map for this step, so do the step wherever it is." end
  if g.cur == s.i and ns.GuideAtLoop and ns.GuideAtLoop() then
    return s.walks and "The step's path is on your minimap, in blue." or "You're at the camp. Follow the blue loop."
  end
  if g.cur == s.i and ns.GuideInArea and ns.GuideInArea() then return ns.Word("game.card.in-area") end
  local continent, px, py = ns.PlayerWorldPos()
  local t = ns.TrackTarget("e")
  t = t and (t.guided or t.pasted) and t or nil
  if t and g.cur == s.i then
    local ways, onward = ui.ArrowWhere(t, continent, px, py)
    if ways then return ways .. (onward and "" or Zone(s)) end
  end
  if not continent then return s.zone or "" end
  if continent ~= s.inst then return "on another continent" .. Zone(s) end
  return string.format("%d yd%s", ns.Geo.Dist(s.wx, s.wy, px, py), Zone(s))
end
ns.GuideWhere = WhereText

local function MobLevel(s, k)
  if type(s.lv) ~= "table" then return nil end
  local lv = s.lv[k]
  if type(lv) ~= "table" or lv[1] == nil then return "Level not known" end
  local lo, hi = tostring(lv[1]), tostring(lv[2] or lv[1])
  return "Level " .. (lo == hi and lo or (lo .. "-" .. hi))
end
ns.GuideMobLevel = MobLevel

local function WhoText(s)
  if s.kind == "S" and ns.NamesNoVendor and ns.NamesNoVendor(s) then return nil end
  if s.kind == "P" or s.kind == "T" or s.kind == "S" then return s.npc end
  if s.kind == "D" then return string.format("%d quest%s inside", #s.ids, #s.ids == 1 and "" or "s") end
  if s.mobs and #s.mobs > 0 then
    local names = {}
    for k, name in ipairs(s.mobs) do
      local lv = MobLevel(s, k)
      names[k] = lv and (name .. " (" .. lv .. ")") or name
    end
    return table.concat(names, ", ")
  end
  return s.target
end

local function RowText(s, text)
  for k, name in ipairs(s.kind == "O" and s.mobs or {}) do
    local lv = MobLevel(s, k)
    if lv and text:find(name, 1, true) then return text .. "  |cff9e9e9e" .. lv .. "|r" end
  end
  return text
end

local function NextWords(s)
  local words = s.kind == "S" and ns.StepLabel(s) or (s.text ~= "" and s.text) or s.name or ""
  return ui.Icon(StepIcon(s)) .. words
end
local function AfterOf(g, from)
  local d = g.decision
  local after = from and d and d.afterOf and d.afterOf == g.steps[from] and d.afterStep or nil
  if not after or after == g.steps[from] then return nil end
  local back = g.planCur and g.planCur < from and g.planCur or nil
  for k = (back or from) + (back and 0 or 1), #g.steps do
    if k ~= from and (g.state[k] == G.TODO or g.state[k] == G.WAIT) then return g.steps[k] ~= after and after or nil end
  end
  return after
end
function ns.NextAfter(g) return g and g.cur and AfterOf(g, g.cur) or nil end

local function ThenSteps(g, from)
  local lines, shown, rows = {}, g.steps[from or 0], {}
  for _, s in ipairs(ui.AlongShown(g, from)) do rows[s] = true end
  for _, s in ipairs(ui.ChoreSteps(g)) do rows[s] = true end
  local function OnCard(s)
    return rows[s] or (shown ~= nil and ns.Rules.OnCard(shown.kind, shown.ids, s.kind, s.ids and s.ids[1]))
  end
  local after = AfterOf(g, from)
  if after and not OnCard(after) then lines[1] = after end
  local back = g.planCur and from and g.planCur < from and g.planCur or nil
  for k = (back or from or 0) + (back and 0 or 1), #g.steps do
    if #lines == 2 then break end
    local s = g.steps[k]
    if k ~= from and s ~= after and not OnCard(s) and (g.state[k] == G.TODO or g.state[k] == G.WAIT) then
      lines[#lines + 1] = s
    end
  end
  return lines
end

function ui.CarriedBy(s, id, o)
  local text = type(o) == "table" and Plain(o.text)
  if type(s.carry) ~= "table" or type(text) ~= "string" then return nil end
  text = text:lower()
  for _, c in ipairs(s.carry) do
    if c.q == id and type(c.n) == "string" and text:find(c.n:lower(), 1, true) then return c end
  end
  return nil
end

local function Objectives(s)
  local out, from = {}, {}
  if s.kind == "P" then return out, from end
  local items = ns.ItemObjectives(s)
  if items then
    for k = 1, #items do from[k] = { id = s.key, k = k } end
    return items, from
  end
  for _, id in ipairs(s.ids or {}) do
    for k, o in ipairs(ns.QuestObjectives(id)) do
      if #out < OBJECTIVES_MOST and type(o) == "table" and not (s.kind == "D" and ui.CarriedBy(s, id, o)) then
        local n = #out + 1
        out[n], from[n] = o, { id = id, k = k }
      end
    end
  end
  return out, from
end

local function Height(fs) return math.max(12, fs:GetStringHeight() or 12) end

local COIN = "%d|TInterface\\MoneyFrame\\UI-%sIcon:0:0:2:0|t"
local function Coins(c)
  c = math.max(0, math.floor(c or 0))
  local s = Plain(Call(GetMoneyString, c)) or Plain(Call(C_CurrencyInfo and C_CurrencyInfo.GetCoinTextureString, c))
  if type(s) == "string" and s ~= "" then return s end
  local g, si, co, parts = math.floor(c / 10000), math.floor(c / 100) % 100, c % 100, {}
  if g > 0 then parts[#parts + 1] = COIN:format(g, "Gold") end
  if si > 0 then parts[#parts + 1] = COIN:format(si, "Silver") end
  if co > 0 or #parts == 0 then parts[#parts + 1] = COIN:format(co, "Copper") end
  return table.concat(parts, " ")
end
ns.Coins = Coins

ui.timerRows, ui.timerFull = {}, {}
ns.guideTimerRows = ui.timerRows
function ui.TimeLeft(sec)
  sec = math.max(0, math.floor(sec))
  if sec >= 3600 then return string.format("%d h %d min left", math.floor(sec / 3600), math.floor(sec % 3600 / 60)) end
  if sec >= 600 then return string.format("%d min left", math.floor(sec / 60)) end
  return string.format("%d:%02d left", math.floor(sec / 60), sec % 60)
end
function ui.TimerRow(k)
  local r = ui.timerRows[k]
  if r then return r end
  r = { text = Text(cardBody, "GameFontHighlightSmall", C.cyan) }
  r.bar = CreateFrame("StatusBar", nil, cardBody)
  r.bar:SetStatusBarTexture(WHITE)
  r.bar:SetSize(CARD_W - 2 * CARD_PAD, 3)
  r.bar.spans = true
  local bg = r.bar:CreateTexture(nil, "BACKGROUND")
  bg:SetAllPoints()
  bg:SetColorTexture(C.dim[1], C.dim[2], C.dim[3], 1)
  ui.timerRows[k] = r
  return r
end
function ui.Timers(place)
  for _, r in ipairs(ui.timerRows) do r.text:Hide(); r.bar:Hide() end
  if not place then return end
  local g, mine, limits, list = Epic(), {}, {}, {}
  for _, st in ipairs(g and g.steps or {}) do
    for _, id in ipairs(st.ids or {}) do
      mine[id] = true
      if st.limit then limits[id] = st.limit end
    end
  end
  for id, left in pairs(ns.QuestTimers()) do list[#list + 1] = { id = id, left = left, rank = mine[id] and 0 or 1 } end
  table.sort(list, function(a, b)
    if a.rank ~= b.rank then return a.rank < b.rank end
    if a.left ~= b.left then return a.left < b.left end
    return a.id < b.id
  end)
  for k, t in ipairs(list) do
    local r = ui.TimerRow(k)
    local full = math.max(ui.timerFull[t.id] or 0, t.left, limits[t.id] or 0)
    ui.timerFull[t.id] = full
    local late = t.left < full / 5
    local c = late and C.red or C.cyan
    r.text:SetText((Plain(Call(C_QuestLog.GetTitleForQuestID, t.id)) or "A timed quest") .. ": " .. ui.TimeLeft(t.left))
    r.text:SetTextColor(c[1], c[2], c[3])
    place(r.text, nil, 2)
    r.bar:SetStatusBarColor(c[1], c[2], c[3], 1)
    r.bar:SetMinMaxValues(0, full)
    r.bar:SetValue(t.left)
    place(r.bar, 3, 5)
  end
end

ui.alongRows = {}
ns.guideAlongRows = ui.alongRows
function ui.AlongYards(s, continent, px, py)
  if not (px and s.wx and s.inst == continent) then return math.huge end
  local d = ns.Geo.Dist(s.wx, s.wy, px, py)
  if s.loop then d = math.min(d, (select(3, ns.NearestOnLoop(s, px, py)))) end
  return d
end
function ui.AlongSteps(g, i)
  local out = {}
  if not g then return out end
  local continent, px, py = ns.PlayerWorldPos()
  local shown = g.steps[i or 0]
  if not (shown and px and shown.wx and shown.inst == continent) then return out end
  local leg = {}
  for _, p in ipairs(shown.al or {}) do leg[p] = true end
  local seen, yards, at = {}, {}, {}
  for j, s in ipairs(g.steps) do
    local key = (s.ids[1] or "") .. "\n" .. (s.target or s.text)
    if j ~= i and not seen[key] and s.kind == "O" and g.state[j] == G.TODO and s.wx and s.inst == continent
       and not ns.Rules.OnCard(shown.kind, shown.ids, s.kind, s.ids[1])
       and ((s.p and leg[s.p]) or ns.Rules.SpawnedNear(s.sp, px, py)) then
      seen[key], yards[s], at[s] = true, ui.AlongYards(s, continent, px, py), j
      out[#out + 1] = s
    end
  end
  for _, row in ipairs(shown.passing or {}) do
    local p = row.sp and row.sp[1]
    if p then
      local s = {kind="O", ids={row.q}, inst=continent, wx=p[1], wy=p[2], target=row.target,
                 text=row.target, mobs={row.target}, sp=row.sp}
      local key = row.q .. "\n" .. row.target
      local o = ns.StepObjective(s)
      if o and not Plain(o.finished) and not seen[key] then
        seen[key], yards[s], at[s] = true, ui.AlongYards(s, continent, px, py), math.huge
        out[#out + 1] = s
      end
    end
  end
  for j, s in ipairs(g.steps) do
    if j ~= i and s.kind == "P" and leg[s.p] and s.inst == continent and s.wx and g.state[j] == G.TODO
       and not s.maybe and not s.group and not s.ac then
      yards[s], at[s] = ui.AlongYards(s, continent, px, py), j
      out[#out + 1] = s
    end
  end
  local after = g.decision and g.decision.afterStep
  for _, s in ipairs(ns.Arbiter.givers or {}) do
    if s ~= shown and s ~= after and not at[s] and s.wx and s.inst == continent then
      yards[s], at[s] = ui.AlongYards(s, continent, px, py), s.i or math.huge
      out[#out + 1] = s
    end
  end
  table.sort(out, function(a, b) if yards[a] ~= yards[b] then return yards[a] < yards[b] end return at[a] < at[b] end)
  return out
end
function ui.AlongShown(g, i)
  return ns.Options().card.along and ui.AlongSteps(g, i) or {}
end
function ui.AlongObjective(s)
  if s.get then return nil end
  local own, ownK = nil, nil
  if s.kind == "O" and ns.StepObjective then own, ownK = ns.StepObjective(s) end
  if own then
    if not Plain(own.finished) then return own, s.ids[1], ownK end
    return nil
  end
  local objs, from = Objectives(s)
  for j, each in ipairs(objs) do
    if not Plain(each.finished) and Plain(each.text) then return each, from[j].id, from[j].k end
  end
  return nil
end
function ui.RowKeys(g, id, k, o)
  for _, t in ipairs(g and g.steps or {}) do
    local mobs = type(t.mobs) == "table" and #t.mobs > 0 and t.mobs
    if mobs and t.kind == "O" and t.ids and t.ids[1] == id and select(2, ns.StepObjective(t)) == k then
      return mobs, ns.MobGives(t)
    end
    if mobs and t.kind == "S" and t.key == id then return mobs, true end
  end
  return { ns.ObjectiveThing(ns.PlainText and ns.PlainText(o.text) or Plain(o.text)) }, false
end
function ui.RowColours(g, s, along)
  local keys, at, lefts = {}, {}, {}
  local function add(id, k, o)
    local n = #keys + 1
    local mobs, gives = ui.RowKeys(g, id, k, o)
    keys[n] = mobs
    at[n], lefts[n] = id .. ":" .. k, gives and ns.ObjectiveLeft(o) or nil
  end
  if s then
    local objs, from = Objectives(s)
    for n, o in ipairs(objs) do add(from[n].id, from[n].k, o) end
  end
  for _, a in ipairs(along or {}) do
    local o, id, k = ui.AlongObjective(a)
    if o then add(id, k, o) end
  end
  local colours, changed = ns.RowColours(keys, lefts)
  local out = {}
  for n, where in ipairs(at) do out[where] = colours[n] end
  if changed and ui.Badges then ui.Badges() end
  return out
end
ui.ALONG_SHOWN = 4
ui.alongBox = Scroller(cardBody)
ui.alongBox:Hide()
ns.guideAlongBox = ui.alongBox
ui.alongShown = {}
ui.ALONG_TAG = UI.Colored(C.cyan, "Along the way")
local function AlongItems()
  if ui.AlongItems then ui.AlongItems() end
end
ui.SCOPE_ART, ui.SCOPE, ui.SCOPE_GAP = 1405818, 12, 4
function ui.ScopeTip(self)
  if SetCursor and self.can then SetCursor(ui.HAND) end
  GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
  GameTooltip:AddLine(ns.Word("game.card.focus"), C.gold[1], C.gold[2], C.gold[3])
  if not self.can then GameTooltip:AddLine(ns.Word("game.card.focus-parked"), C.muted[1], C.muted[2], C.muted[3], true) end
  GameTooltip:Show()
end
function ui.ScopeClicked(self)
  GameTooltip:Hide()
  if self.can then ns.Arbiter.Focus(self.step) end
end
function ui.Scope(parent)
  local b = CreateFrame("Button", nil, parent)
  b:SetSize(ui.SCOPE, ui.SCOPE)
  b.art = b:CreateTexture(nil, "ARTWORK")
  b.art:SetAllPoints()
  b.art:SetTexture(ui.SCOPE_ART)
  b.art:SetTexCoord(0.08, 0.92, 0.08, 0.92)
  b:SetHighlightTexture("Interface\\Buttons\\ButtonHilight-Square", "ADD")
  b:SetScript("OnEnter", ui.ScopeTip)
  b:SetScript("OnLeave", ui.QuestTipGone)
  b:SetScript("OnClick", ui.ScopeClicked)
  return b
end
function ui.ScopeFor(b, g, s)
  b.step, b.can = s, ns.Arbiter.CanFocus(g, ns.Arbiter.H, s) and true or false
  b.art:SetDesaturated(not b.can)
  b.art:SetAlpha(b.can and 1 or 0.5)
  b:Show()
end

function ui.Along(steps, colours, place, width, g)
  for _, r in ipairs(ui.alongRows) do r:Hide(); r.badge:Hide(); r.bar:Hide(); r.scope:Hide() end
  ui.alongBox:Hide()
  ui.alongShown = {}
  if not place or not steps or #steps == 0 then return AlongItems() end
  local box, w = ui.alongBox, width or ui.BodyW()
  box:SetWidth(w)
  box.child:SetWidth(w)
  local y, seen = 0, 0
  for n, s in ipairs(steps) do
    local r = ui.alongRows[n]
    if not r then
      r = BadgeRow(box.child)
      r.bar = ObjBar(box.child)
      r.box:EnableMouse(true)
      r.box:SetScript("OnEnter", ui.QuestTip)
      r.box:SetScript("OnLeave", ui.QuestTipGone)
      r.box:SetScript("OnMouseUp", ui.QuestClicked)
      r.scope = ui.Scope(box.child)
      ui.alongRows[n] = r
    end
    local o, id, k = ui.AlongObjective(s)
    r.box.quest = id or s.ids[1]
    r.box.name = Plain(Call(C_QuestLog.GetTitleForQuestID, r.box.quest)) or s.name or s.text
    UI.Line.Icon(r, StepIcon(s))
    r:SetText((o and ns.ObjectiveTitle(o) or s.text) .. " " .. ui.ALONG_TAG)
    if o then ShowObjective(r.badge, r.bar, o, colours[id .. ":" .. k]) else r.badge:Hide() end
    r.box:ClearAllPoints()
    r.box:SetPoint("TOPLEFT", box.child, "TOPLEFT", 0, -y)
    r.box:SetWidth(w - 6 - ui.SCOPE - ui.SCOPE_GAP)
    r:Show()
    UI.Line.Fit(r)
    r.scope:ClearAllPoints()
    r.scope:SetPoint("LEFT", r.box, "RIGHT", ui.SCOPE_GAP, 0)
    if g and g == ns.GuideInfo() then ui.ScopeFor(r.scope, g, s) end
    if s.kind == "O" then ui.alongShown[#ui.alongShown + 1] = { s = s, row = r } end
    y = y + Height(r) + 2
    if o then
      r.bar:ClearAllPoints()
      r.bar:SetPoint("TOPLEFT", box.child, "TOPLEFT", 0, -y)
      r.bar:SetWidth(w - 6)
      r.bar:Show()
      y = y + 4 + 4
    else
      r.bar:Hide()
    end
    if n <= ui.ALONG_SHOWN then seen = y end
  end
  box:SetHeight(seen)
  box:Fit(y)
  place(box, seen, 0)
  AlongItems()
end

ui.choreRows, ui.CHORES_SHOWN, ui.LATER_W = {}, 3, 60
ns.guideChoreRows = ui.choreRows
function ui.ChoreRow(k)
  if ui.choreRows[k] then return ui.choreRows[k] end
  local r = { text = ui.Line(cardBody, "GameFontHighlightSmall", C.ivory), spells = {} }
  r.side = CreateFrame("Frame", nil, r.text.box)
  r.far = Text(r.side, "GameFontHighlightSmall", C.muted, "RIGHT")
  r.later = FlatButton(r.side, ns.Rules.Say("later"), ui.LATER_W, function(self)
    local g = ns.GuideInfo()
    for i, s in ipairs(g and g.steps or {}) do if s == self.step then return ns.Arbiter.Later(i) end end
  end)
  r.later:SetHeight(18)
  r.later:SetPoint("RIGHT", r.side, "RIGHT", 0, 0)
  UI.Line.Beside(r.text, r.side, "TOPRIGHT", 0)
  r.money = ui.Line(cardBody, "GameFontHighlightSmall", C.ivory)
  ui.choreRows[k] = r
  return r
end
function ui.ChoreSteps(g)
  local out = {}
  if not g or g.pasted then return out end
  for _, i in ipairs(g.choresDue or {}) do
    local s = g.steps[i]
    if s and i ~= g.cur and #out < ui.CHORES_SHOWN then out[#out + 1] = s end
  end
  return out
end
function ui.ChoresHere(g)
  local out = {}
  local continent, px, py = ns.PlayerWorldPos()
  if not px then return out end
  for _, s in ipairs(ui.ChoreSteps(g)) do
    if s.wx and s.inst == continent then
      local d = ns.Geo.Dist(s.wx, s.wy, px, py)
      if d <= ns.Arbiter.Reach("back") then out[#out + 1] = { s = s, d = d } end
    end
  end
  table.sort(out, function(a, b) return a.d < b.d end)
  return out
end
function ui.LeadYards(g, s)
  local t = ns.TrackTarget and ns.TrackTarget("e")
  if t and (t.guided or t.pasted) and t.along and g.cur == s.i then return t.along end
  local continent, px, py = ns.PlayerWorldPos()
  if px and s.wx and continent == s.inst then return ns.Geo.Dist(s.wx, s.wy, px, py) end
  return nil
end
function ui.CostText(s)
  if s.kind ~= "S" or not s.cost then return nil end
  local cost = ns.Word("both.chore.cost", { coins = Coins(s.cost) })
  local have = Plain(Call(GetMoney))
  if not have then return cost end
  return ns.Word("both.chore.money", { cost = cost, have = (have < s.cost and "|cffff1919" or "|cff19ff19")
    .. ns.Word("both.chore.have", { coins = Coins(have) }) .. "|r" })
end
function ui.Chores(g, lay, now)
  if not (g and lay) then
    for _, r in ipairs(ui.choreRows) do
      r.text:Hide()
      r.later:Hide()
      r.money:Hide()
      ui.Spells(nil, nil, r.spells)
    end
    parts.hereLabel:Hide()
    ui.choreUsed = 0
    return
  end
  local continent, px, py = ns.PlayerWorldPos()
  local list, beside = {}, {}
  for _, c in ipairs(ui.ChoresHere(g)) do beside[c.s] = true end
  if now then
    for _, c in ipairs(ui.ChoresHere(g)) do list[#list + 1] = c.s end
  else
    for _, s in ipairs(ui.ChoreSteps(g)) do if not beside[s] then list[#list + 1] = s end end
  end
  if now and #list > 0 then
    lay.Rule()
    lay.Place(parts.hereLabel, nil, 3)
  elseif now then
    parts.hereLabel:Hide()
  end
  for _, s in ipairs(list) do
    ui.choreUsed = (ui.choreUsed or 0) + 1
    local r = ui.ChoreRow(ui.choreUsed)
    local font = now and "GameFontHighlight" or "GameFontHighlightSmall"
    r.text:SetFontObject(font)
    r.text:SetTextColor(unpack(C.ivory))
    UI.Line.Wrap(r.text, now)
    UI.Line.Icon(r.text, StepIcon(s))
    local title, spells = ui.Titled(s)
    if not now then title, spells = ns.StepLabel(s), nil end
    r.text:SetText(title)
    r.far:SetText((px and s.wx and s.inst == continent)
      and ns.Word("both.chore.far", { n = math.floor(ns.Geo.Dist(s.wx, s.wy, px, py)) }) or "")
    local key = now and (ui.LATER_W + UI.Line.KEY_GAP) or 0
    r.far:ClearAllPoints()
    r.far:SetPoint("RIGHT", r.side, "RIGHT", -key, 0)
    local line = ns.PlainNumber((select(2, Call(r.text.GetFont, r.text)))) or 12
    r.side:SetSize(math.ceil(ns.PlainNumber(Call(r.far.GetStringWidth, r.far)) or 0) + key, line)
    r.later.step = s
    r.later:SetShown(now and true or false)
    lay.Rule()
    local right = ui.BodyW() - lay.Width()
    lay.Place(r.text, 0, 0, nil, right)
    lay.y = lay.y + math.max(now and 18 or 12, Height(r.text)) + 2
    local cost = ui.CostText(s)
    local indent = r.text.iconArt and (UI.Line.ICON + UI.Line.ICON_GAP) or 0
    if cost then
      r.money:SetText(cost)
      lay.Place(r.money, nil, 2, indent, right)
    else
      r.money:Hide()
    end
    ui.Spells(spells, lay, r.spells, indent)
    lay.y = lay.y + 2
  end
end

function ui.LevelIn()
  local sec, _, level = ns.GuideLevelIn()
  if not sec then return "" end
  local m = math.floor(sec / 60 + 0.5)
  return string.format("Level %d in %s", level, m < 1 and "under a minute" or m < 60 and ("about " .. m .. " min")
    or string.format("about %d h %d min", math.floor(m / 60), m % 60))
end

function ui.Head(g, s, i, done, all)
  local run = ns.GuideStaged(g)
  local stage, left = run and s and ns.GuideStage(i), 0
  if stage == "prep" then
    for k = 1, run - 1 do
      if g.state[k] ~= G.DONE and g.state[k] ~= G.SKIPPED then left = left + 1 end
    end
  end
  local steps = not s and "All done" or left > 0 and ns.Count("game.card.prep-left", left)
    or ns.Word("game.card.steps", { done = done, all = all })
  local level = ui.LevelIn()
  cardSub:SetText(steps .. (level ~= "" and ("  |  " .. level) or ""))
end

ui.carefulLine = Text(cardBody, "GameFontHighlightSmall", C.red)
ns.guideCareful = ui.carefulLine
function ui.Careful(s, place)
  local lines = {}
  for note in ((s and s.careful or "") .. "; "):gmatch("(.-); ") do
    if note ~= "" then lines[#lines + 1] = note end
  end
  if s and s.cl then lines[#lines + 1] = ns.Word("both.careful.close") end
  if #lines > 0 then
    local warn = ui.Icon(ui.WARN_ART)
    ui.carefulLine:SetText(warn .. table.concat(lines, "\n" .. warn))
    place(ui.carefulLine, nil, 3)
  else
    ui.carefulLine:Hide()
  end
end

ui.movesLine = Text(cardBody, "GameFontHighlightSmall", C.cyan)
ns.guideMoves = ui.movesLine
function ui.Moves(s, place)
  if s and s.mv then
    ui.movesLine:SetText(s.mv)
    place(ui.movesLine, nil, 3)
  else
    ui.movesLine:Hide()
  end
end

function ui.Said(s)
  local names, words = s.mobs and #s.mobs > 0 and s.mobs or { s.target }, {}
  for _, o in ipairs(Objectives(s)) do words[#words + 1] = Plain(o.text) or "" end
  local all = table.concat(words, "\n")
  for _, name in ipairs(names) do
    if not all:find(name, 1, true) then return false end
  end
  return #names > 0 and #words > 0
end


function ui.RenderHead(g, s, i)
  local done, all = g.done, g.all
  if not g.pasted then done, all = ns.GuideRunProgress() end
  SetRing(all > 0 and done / all or 0)
  cardTitle:SetText(g.name)
  ui.Head(g, s, i, done, all)
  ui.StageTrack(g, ns.GuideStage(i or #g.steps))
end

function ui.StageTrack(g, stage)
  local fills, body, words, at = StageFills(g), ui.BodyW(), 0, 0
  stageRow:SetWidth(body)
  for k, part in ipairs(stageParts) do
    if part.key == stage then at = k end
    part.done = at == 0 and (fills[part.key] or 0) >= 1
    part.wide = math.ceil(ns.PlainNumber(Call(part.label.GetStringWidth, part.label)) or 0) + (part.done and (STAGE_TICK_W + 1) or 0)
    words = words + part.wide
  end
  local gap, x = math.max(10, (body - words) / (#stageParts - 1)), 0
  for _, part in ipairs(stageParts) do
    part.tick:SetShown(part.done)
    part.tick:ClearAllPoints()
    part.tick:SetPoint("LEFT", stageRow, "LEFT", x, 0)
    part.label:ClearAllPoints()
    part.label:SetPoint("LEFT", stageRow, "LEFT", x + (part.done and (STAGE_TICK_W + 1) or 0), 0)
    part.label:SetTextColor(unpack(part.key == stage and C.blue or part.done and C.ivory or C.muted))
    x = x + part.wide
    if part.rule then
      part.rule:ClearAllPoints()
      part.rule:SetPoint("LEFT", stageRow, "LEFT", x + 3, 0)
      part.rule:SetWidth(math.max(1, gap - 6))
    end
    x = x + gap
  end
end

function ui.RenderFace(g, s)
  local faceId = s and FaceOf(g, s)
  local painted = faceId and SetPortraitTextureFromCreatureDisplayID
    and (face.painted == faceId or pcall(SetPortraitTextureFromCreatureDisplayID, face.tex, faceId))
  face.painted = painted and faceId or nil
  face:SetShown(painted and true or false)
  return painted and FACE + 4 or 0
end

function ui.Layout(faceBottom)
  local lay = { y = 0, placed = false, due = false, rules = 0 }
  for _, r in ipairs(ui.rules) do r[1]:Hide(); r[2]:Hide() end
  function lay.Rule()
    if not lay.due then return end
    lay.due, lay.rules = false, lay.rules + 1
    ui.rules[lay.rules] = ui.rules[lay.rules] or ui.NewRule(cardBody)
    ui.PlaceRule(ui.rules[lay.rules], cardBody, lay.y + 3)
    lay.y = lay.y + 11
  end
  function lay.Part() if lay.placed then lay.due, lay.placed = true, false end end
  function lay.Width() return ui.BodyW() - (lay.y < faceBottom and FACE + 6 or 0) end
  function lay.Place(region, height, gap, x, right)
    lay.Rule()
    local at = region.box or region
    at:ClearAllPoints()
    at:SetPoint("TOPLEFT", cardBody, "TOPLEFT", x or 0, -lay.y)
    if region.SetWordWrap then
      at:SetPoint("RIGHT", cardBody, "RIGHT", -(right or (lay.y < faceBottom and FACE + 6 or 0)), 0)
    elseif region.spans then
      at:SetPoint("RIGHT", cardBody, "RIGHT", 0, 0)
    end
    region:Show()
    if region.box then UI.Line.Fit(region) end
    lay.placed = true
    lay.y = lay.y + (height or Height(region)) + (gap or 3)
  end
  function lay.Label(label)
    lay.Rule()
    label:ClearAllPoints()
    label:SetPoint("TOPLEFT", cardBody, "TOPLEFT", 0, -lay.y - 1)
    label:Show()
  end
  return lay
end

function ui.KindBefore(fs, lay, art, right)
  lay.Rule()
  local top = lay.y
  parts.kind:SetTexture(art)
  parts.kind:ClearAllPoints()
  parts.kind:SetPoint("TOPLEFT", cardBody, "TOPLEFT", 0, -top - 1)
  parts.kind:Show()
  lay.Place(fs, nil, 0, ui.NOW_X, right)
  lay.y = math.max(lay.y, top + ui.NOW_ICON + 2) + 2
  parts.kindOn = fs
  return top
end

function ui.Nested(s, top, lay)
  local short, long = ns.GuideNestedLines(s)
  if not short then
    parts.nestedMark:Hide(); parts.nestedShort:Hide(); parts.nestedLong:Hide()
    return
  end
  local said = math.min(parts.name:GetStringWidth() or 0, parts.name:GetWidth() or 0)
  parts.nestedMark:SetTexture(ui.WARN_ART)
  parts.nestedMark:ClearAllPoints()
  parts.nestedMark:SetPoint("TOPLEFT", cardBody, "TOPLEFT", ui.NOW_X + said + 6, -top + 3)
  parts.nestedMark:Show()
  lay.y = math.max(lay.y, top + ui.NESTED_SIZE - 2)
  parts.nestedShort:SetText(short)
  lay.Place(parts.nestedShort, nil, 2, ui.NOW_X)
  parts.nestedLong:SetText(long)
  lay.Place(parts.nestedLong, nil, 3, ui.NOW_X)
end

ui.PAGE_ART = "Interface\\Icons\\INV_Misc_Note_01"
ui.PAGE_SIZE, ui.TEXT_W, ui.TEXT_MOST_H = 16, 320, 420
parts.page = CreateFrame("Button", nil, cardBody)
parts.page:SetSize(ui.PAGE_SIZE, ui.PAGE_SIZE)
parts.page.art = parts.page:CreateTexture(nil, "ARTWORK")
parts.page.art:SetAllPoints()
parts.page.art:SetTexture(ui.PAGE_ART)
parts.page:SetHighlightTexture("Interface\\Buttons\\ButtonHilight-Square", "ADD")
function ui.QuestTip(self)
  if SetCursor then SetCursor(ui.HAND) end
  if not ui.HasQuestText(self.quest) then return end
  GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
  local head = self ~= parts.page and ns.Word("game.card.quest", { quest = self.name }) or "Quest text"
  GameTooltip:AddLine(head, C.gold[1], C.gold[2], C.gold[3])
  GameTooltip:AddLine(ui.textBox and ui.textBox:IsShown() and ui.textBox.quest == self.quest
    and "Click to close the quest's text." or "Click to read the quest's full text.", C.muted[1], C.muted[2], C.muted[3], true)
  GameTooltip:Show()
end
function ui.QuestTipGone()
  if ResetCursor then ResetCursor() end
  GameTooltip:Hide()
end
function ui.QuestClicked(self)
  GameTooltip:Hide()
  ui.ToggleQuestText(self.quest, self.name)
  ui.SayQuestClicked(self.quest)
end
parts.page:SetScript("OnEnter", ui.QuestTip)
parts.page:SetScript("OnLeave", ui.QuestTipGone)
parts.page:SetScript("OnClick", ui.QuestClicked)
parts.page:Hide()

ui.CLICK_FRAME, ui.CLICK_COPIES, ui.CLICK_GAP = 45, 3, 0.1
ui.clicks = 0
function ui.SayQuestClicked(id)
  id = tonumber(id)
  if not (id and ns.StripLive and ns.StripLive()) then return end
  ui.clicks = ui.clicks % 255 + 1
  local w = ns.NewWriter()
  w:u8(ui.CLICK_FRAME); w:u24(id); w:u8(ui.clicks)
  ns.SendFrame(w.bytes, ui.CLICK_COPIES, ui.CLICK_GAP)
end

function ui.PlanText(id)
  local sh = IndexOfAzerothShared
  local qt = type(sh) == "table" and type(sh.epic) == "table" and type(sh.epic.qt) == "table" and sh.epic.qt or nil
  if not qt then return nil end
  if ui.planTextOf ~= qt then
    ui.planTextOf, ui.planTexts = qt, {}
    for _, q in ipairs(qt) do
      if type(q) == "table" and tonumber(q[1]) then ui.planTexts[tonumber(q[1])] = { text = q[2] or "", todo = q[3] or "" } end
    end
  end
  return ui.planTexts[id]
end

function ui.PlayerWords(text)
  local fill = { name = Plain(Call(UnitName, "player")), race = Plain(Call(UnitRace, "player")),
                 class = Plain(Call(UnitClass, "player")) }
  local female = Plain(Call(UnitSex, "player")) == 3
  text = text:gsub("<([%a ]+)/([%a ]+)>", function(he, she) return female and she or he end)
  return (text:gsub("<(%a+)>", function(k) return fill[k:lower()] or nil end))
end

function ui.HasQuestText(id)
  return id and (Plain(Call(C_QuestLog.GetLogIndexForQuestID, id)) ~= nil or ui.PlanText(id) ~= nil) or false
end

function ui.QuestText(id)
  local index = Plain(Call(C_QuestLog.GetLogIndexForQuestID, id))
  if index and ns.QuestLogText then
    local d, o = ns.QuestLogText(index, id)
    if d or o then
      local rows = {}
      for _, ob in ipairs(ns.QuestObjectives(id)) do
        local t = type(ob) == "table" and ns.PlainText(ob.text)
        if t and t ~= "" then rows[#rows + 1] = t end
      end
      return { todo = o or "", rows = rows, text = d or "", game = true }
    end
  end
  local mine = ui.PlanText(id)
  if not mine then return nil end
  return { todo = ui.PlayerWords(mine.todo), rows = {}, text = ui.PlayerWords(mine.text), game = false }
end

function ui.TextBox()
  if ui.textBox then return ui.textBox end
  local box = UI.Panel(CreateFrame("Frame", "IndexOfAzerothQuestText", UIParent, "BackdropTemplate"))
  ui.textBox, ns.guideTextBox = box, box
  box:SetFrameStrata("DIALOG")
  box:SetToplevel(true)
  box:SetClampedToScreen(true)
  box:EnableMouse(true)
  box:SetWidth(ui.TEXT_W)
  tinsert(UISpecialFrames, "IndexOfAzerothQuestText")
  box.title = Text(box, "GameFontNormal", C.gold)
  box.title:SetPoint("TOPLEFT", 10, -10)
  box.title:SetPoint("RIGHT", box, "RIGHT", -30, 0)
  box.close = FlatButton(box, "x", 18, function() box:Hide() end)
  box.close:SetSize(18, 18)
  box.close:SetPoint("TOPRIGHT", -6, -6)
  box.keys = CreateFrame("Frame", nil, box)
  box.keys:SetPoint("BOTTOMLEFT", 10, 10)
  box.keys:SetPoint("BOTTOMRIGHT", -8, 10)
  box.keys:SetHeight(0)
  box.scroll = Scroller(box)
  box.scroll:SetPoint("TOPLEFT", 10, -34)
  box.lines = {}
  for k, look in ipairs({ { "GameFontDisableSmall", C.muted }, { "GameFontHighlight", C.ivory },
                          { "GameFontHighlightSmall", C.ivory }, { "GameFontDisableSmall", C.muted },
                          { "GameFontHighlight", C.ivory }, { "GameFontDisableSmall", C.muted } }) do
    box.lines[k] = Text(box.scroll.child, look[1], look[2])
    box.lines[k]:SetWidth(ui.TEXT_W - 30)
  end
  box:SetScript("OnHide", function(self) self.quest = nil end)
  box:Hide()
  return box
end

function ui.ToggleQuestText(id, name)
  local box = ui.TextBox()
  if box:IsShown() and box.quest == id then return box:Hide() end
  local q = id and ui.QuestText(id)
  if not q then return box:Hide() end
  box.title:SetText((name or "") .. (q.game and "" or " |cff9d9d9d(not picked up yet)|r"))
  box.scroll.child:SetAlpha(q.game and 1 or 0.72)
  box.dimmed = not q.game
  local words = { q.todo ~= "" and "QUEST OBJECTIVES" or "", q.todo, table.concat(q.rows, "\n"),
                  q.text ~= "" and "DESCRIPTION" or "", q.text,
                  q.game and "The game's text from your quest log." or "This quest isn't in your log. The text comes from the Index's quest data." }
  local y = 0
  for k, fs in ipairs(box.lines) do
    fs:SetText(words[k])
    fs:ClearAllPoints()
    if words[k] ~= "" then
      fs:SetPoint("TOPLEFT", box.scroll.child, "TOPLEFT", 0, -y)
      fs:Show()
      y = y + Height(fs) + ((k == 1 or k == 4) and 3 or 10)
    else
      fs:Hide()
    end
  end
  local keys = tonumber(box.keys:GetHeight()) or 0
  box:SetHeight(math.min(ui.TEXT_MOST_H, y + 44 + keys))
  box.scroll:SetPoint("BOTTOMRIGHT", box, "BOTTOMRIGHT", -8, 10 + keys)
  box.scroll:Reset(y)
  box:ClearAllPoints()
  local x = card:GetCenter()
  local right = (tonumber(x) or 0) < (tonumber(UIParent:GetWidth()) or 0) / 2
  if right then box:SetPoint("TOPLEFT", card, "TOPRIGHT", 6, 0) else box:SetPoint("TOPRIGHT", card, "TOPLEFT", -6, 0) end
  box.quest = id
  box:Show()
end

function ui.KeepQuestText()
  local box = ui.textBox
  if not (box and box:IsShown()) then return end
  if parts.page:IsShown() and parts.page.quest == box.quest then return end
  for _, r in ipairs(ui.alongRows) do
    if r:IsShown() and r.box.quest == box.quest then return end
  end
  box:Hide()
end

function ui.Titled(s)
  local own = ns.StepLabel(s)
  local list = s.kind == "S" and s.what == "train" and type(s.spells) == "table" and s.spells or {}
  if #list == 1 and own:find(tostring(list[1].name), 1, true) then return own, {} end
  if #list > 1 and (s.npc or "") ~= "" then return ns.Word("both.chore.train", { npc = s.npc }), list end
  return own, list
end
ui.SPELLS_MOST, ui.spellRows = 8, {}
function ui.Spells(list, lay, rows, x)
  rows = rows or ui.spellRows
  list = list or {}
  local shown = math.min(#list, ui.SPELLS_MOST)
  for k = 1, math.max(shown + 1, #rows) do
    local text
    if k <= shown then
      local e = list[k]
      text = tostring(e.name) .. ((e.rank or "") ~= "" and (" (" .. e.rank .. ")") or "") .. ": " .. Coins(e.cost or 0)
    elseif k == shown + 1 and #list > shown then
      text = string.format("and %d more spells", #list - shown)
    end
    local row = rows[k]
    if text then
      row = row or Text(cardBody, "GameFontHighlightSmall", C.ivory)
      rows[k] = row
      row:SetText(text)
      lay.Place(row, nil, 1, x or 10)
    elseif row then
      row:Hide()
    end
  end
end

function ui.Sentence(g, s)
  if s.kind == "S" then return (ui.Titled(s)) end
  local track = BossTrack(g, s)
  if track then
    for _, b in ipairs(track) do
      if b.now then return ns.Word("game.card.kill-boss", { boss = b.name }), SKULL end
    end
    return ns.Word("game.card.leave", { dungeon = s.name or "" }), SKULL
  end
  return (s.text ~= "" and s.text) or s.name or "", s.kind == "D" and DOOR or nil
end
function ui.ForLine(s, sentence)
  if s.kind == "D" then return ns.Count("game.card.run-quests", #s.ids) end
  local quest = s.fq or (s.kind == "O" and s.name) or nil
  if quest and not sentence:find(quest, 1, true) then return ns.Word("game.card.for-quest", { quest = quest }) end
  return nil
end
function ui.WhoWhere(g, s)
  local who = s.kind ~= "D" and WhoText(s) or nil
  if s.kind == "O" and ui.Said(s) then who = nil end
  if who and ui.Sentence(g, s):find(who, 1, true) then who = nil end
  local where = WhereText(g, s) or ""
  if who and who ~= "" then return where ~= "" and (who .. "  |  " .. where) or who end
  return where
end

function ui.RenderStep(g, s, i, lay)
  lay.Rule()
  local top = lay.y
  local sentence, art = ui.Sentence(g, s)
  local _, spells = ui.Titled(s)
  parts.name:SetText(sentence)
  local nested = ns.GuideNestedLines(s) and (ui.NESTED_SIZE + 8) or nil
  ui.Nested(s, ui.KindBefore(parts.name, lay, art or StepIcon(s), nested), lay)
  local quest = (s.kind == "P" or s.kind == "O" or s.kind == "T") and s.ids[1] or nil
  local page = ui.HasQuestText(quest)
  local inset = ui.NOW_X + (page and (ui.PAGE_SIZE + 4) or 0)
  local small = ui.ForLine(s, sentence)
  parts.forQuest:SetText(small or "")
  if small then lay.Place(parts.forQuest, nil, 2, inset) else parts.forQuest:Hide() end
  parts.where:SetText(ui.WhoWhere(g, s))
  lay.Place(parts.where, nil, 3, small and ui.NOW_X or inset)
  if g.cur == s.i and ns.AutoFlies("e") then
    lay.Place(parts.autoFly, parts.autoFly:GetHeight(), 3, ui.NOW_X)
  else
    parts.autoFly:Hide()
  end
  if page then
    parts.page.quest, parts.page.name = quest, s.name or s.text
    parts.page:ClearAllPoints()
    parts.page:SetPoint("TOPRIGHT", small and parts.forQuest or parts.where, "TOPLEFT", -4, 2)
    parts.page:Show()
  else
    parts.page.quest = nil
    parts.page:Hide()
  end
  ui.Flash(s, top, lay.y)
  local hearthSaid = ui.RenderWhy(g, s, i, lay)
  local tuned, tint = ns.GuideTuned(s)
  if tuned then
    parts.tuned = parts.tuned or Text(cardBody, "GameFontHighlightSmall", C.yellow)
    parts.tuned:SetText(tuned)
    parts.tuned:SetTextColor(unpack(tint))
    lay.Place(parts.tuned, nil, 3, ui.NOW_X)
  elseif parts.tuned then
    parts.tuned:Hide()
  end
  local ghost = s.dd and (s.npc or s.target)
  if ghost then
    parts.dead = parts.dead or Text(cardBody, "GameFontHighlightSmall", C.bone)
    parts.dead:SetText(ns.Word("both.dead.npc", { npc = ghost }))
    lay.Place(parts.dead, nil, 3, ui.NOW_X)
  elseif parts.dead then
    parts.dead:Hide()
  end
  local cost = ui.CostText(s)
  if cost then
    parts.money:SetText(cost)
    lay.Place(parts.money, nil, 2, ui.NOW_X)
  else
    parts.money:Hide()
  end
  ui.Spells(spells, lay, nil, ui.NOW_X + 10)
  ui.RenderEasy(g, s, i, lay)
  ui.Careful(s, lay.Place)
  ui.Moves(s, lay.Place)
  if s.group and g.state[i] ~= G.PARKED then
    parts.group = parts.group or Text(cardBody, "GameFontHighlightSmall", C.cyan)
    parts.group:SetText("This is a group quest. If you're on your own, park it and the guide comes back to the quest later.")
    lay.Place(parts.group, nil, 3)
  elseif parts.group then
    parts.group:Hide()
  end
  ui.TripLines(s, lay, hearthSaid)
end

function ui.Flash(s, top, bottom)
  if ui.flashFor ~= s then
    if ui.flashFor ~= nil then ui.flashLeft = ui.FLASH end
    ui.flashFor = s
  end
  parts.flash:ClearAllPoints()
  parts.flash:SetPoint("TOPLEFT", cardBody, "TOPLEFT", -5, -top + 3)
  parts.flash:SetPoint("BOTTOMRIGHT", cardBody, "TOPRIGHT", 5, -bottom + 1)
  ui.FlashTick(0)
end
function ui.FlashTick(dt)
  ui.flashLeft = math.max(0, (ui.flashLeft or 0) - dt)
  parts.flash:SetAlpha(ui.flashLeft / ui.FLASH)
  parts.flash:SetShown(ui.flashLeft > 0)
end

function ui.RenderWhy(g, s, i, lay)
  local line, code, args = ns.GuideReasonLine(s, g.state[i])
  local colour = C.cyan
  local hearthSaid = code == "hearth" and line ~= nil
  if s.kind == "D" and not BossTrack(g, s) then line, colour = ui.DoorCheck(g, s) end
  local stops = type(args) == "table" and type(args.stops) == "table" and line and args.stops or nil
  ui.Route(stops, tonumber(args and args.at), lay)
  if line then
    parts.reason:SetText(line)
    parts.reason:SetTextColor(unpack(colour))
    parts.reasonRing:ClearAllPoints()
    parts.reasonRing:SetPoint("TOPLEFT", cardBody, "TOPLEFT", ui.NOW_X, -lay.y - 1)
    parts.reasonRing:Show()
    lay.Place(parts.reason, nil, 3, ui.NOW_X + 13)
  else
    parts.reason:Hide()
    parts.reasonRing:Hide()
  end
  local why = ns.GuideWhyLine(g.state[i], g.why[i])
  local said = g.reason or (type(g.handIn) == "string" and g.handIn) or nil
  if g.state[i] == G.HELD then said = nil end
  if said and i == g.cur then why = said end
  if not said and i == g.cur and g.handIn and g.state[i] ~= G.HELD then why = nil end
  parts.why:SetText(why or "")
  parts.why:SetTextColor(unpack(g.state[i] == G.BLOCKED and C.red or g.state[i] == G.PARKED and C.cyan or C.yellow))
  if why then lay.Place(parts.why, nil, 3, ui.NOW_X) else parts.why:Hide() end
  return hearthSaid
end

function ui.DoorCheck(g, s)
  local pickup, missing, ready, later, given = {}, {}, 0, 0, {}
  for k, st in ipairs(g.steps) do
    if st.kind == "P" and st.ids[1] then pickup[st.ids[1]] = { s = st, state = g.state[k] } end
  end
  for _, id in ipairs(s.given or {}) do given[id] = true end
  for _, id in ipairs(s.ids or {}) do
    if Plain(Call(C_QuestLog.GetLogIndexForQuestID, id)) then
      ready = ready + 1
    elseif not Plain(Call(C_QuestLog.IsQuestFlaggedCompleted, id)) then
      if given[id] then
        later = later + 1
      else
        local p = pickup[id]
        local name = (p and p.s.name) or Plain(Call(C_QuestLog.GetTitleForQuestID, id)) or ns.Word("game.card.door-unnamed")
        local state = p and p.state
        missing[#missing + 1] = state == G.PARKED and ns.Word("game.card.door-parked", { quest = name })
          or state == G.BLOCKED and ns.Word("game.card.door-refused", { quest = name }) or name
      end
    end
  end
  local inside = later > 0 and (" " .. ns.Count("game.card.door-inside", later)) or ""
  local carry, short = ui.DoorCarry(s)
  carry = carry and (" " .. carry) or ""
  if #missing == 0 then
    if ready == 0 then return (later > 0 and ns.Count("game.card.door-inside", later) or "") .. carry, short and C.muted or C.cyan end
    return ns.Count("game.card.door-ready", ready, { dungeon = s.name or "" }) .. inside .. carry, short and C.muted or C.cyan
  end
  return ns.Count("game.card.door-missing", #missing, { quests = ns.AndList(missing) }) .. inside .. carry, C.muted
end

function ui.DoorCarry(s)
  local have, gets = {}, {}
  for _, c in ipairs(type(s.carry) == "table" and s.carry or {}) do
    if type(c.n) == "string" and Plain(Call(C_QuestLog.GetLogIndexForQuestID, c.q)) then
      local held = c.i and (Plain(Call(C_Item and C_Item.GetItemCount or GetItemCount, c.i)) or 0) > 0 or false
      for _, o in ipairs(ns.QuestObjectives(c.q)) do
        if ui.CarriedBy({ carry = { c } }, c.q, o) then held = Plain(o.finished) and true or false end
      end
      if held then
        have[#have + 1] = c.n
      else
        local where = type(c.w) == "string" and c.w or nil
        gets[#gets + 1] = where and type(c.b) == "string" and ns.Word("game.card.door-get-npc", { item = c.n, npc = c.b, place = where })
          or where and ns.Word("game.card.door-get", { item = c.n, place = where })
          or ns.Word("game.card.door-lacking", { item = c.n })
      end
    end
  end
  if #have == 0 and #gets == 0 then return nil end
  local said = #have > 0 and { ns.Word("game.card.door-have", { items = ns.AndList(have) }) } or {}
  for _, g in ipairs(gets) do said[#said + 1] = g end
  return table.concat(said, " "), #gets > 0
end

ui.route = { frame = CreateFrame("Frame", nil, cardBody), stops = {}, RING = 10 }
function ui.Route(stops, at, lay)
  local R = ui.route
  for _, p in ipairs(R.stops) do p.ring:Hide(); p.name:Hide(); p.thread:Hide() end
  if not stops or #stops < 2 then return R.frame:Hide() end
  lay.Rule()
  local n, wide = #stops, lay.Width() - ui.NOW_X
  local cell, high = wide / n, 0
  R.frame:ClearAllPoints()
  R.frame:SetPoint("TOPLEFT", cardBody, "TOPLEFT", ui.NOW_X, -lay.y)
  for k = 1, n do
    local p = R.stops[k]
    if not p then
      p = { ring = CreateFrame("Frame", nil, R.frame), name = Text(R.frame, "GameFontHighlightSmall", C.ivory, "CENTER"),
            thread = R.frame:CreateTexture(nil, "ARTWORK") }
      p.ring:SetSize(R.RING, R.RING)
      p.lines = Circle(p.ring, 16, R.RING / 2 - 1, 1.5)
      p.thread:SetHeight(1)
      p.thread:SetColorTexture(C.ivory[1], C.ivory[2], C.ivory[3], 0.8)
      R.stops[k] = p
    end
    local mid = (k - 0.5) * cell
    local c = k == at and C.gold or C.edge
    for _, line in ipairs(p.lines) do line:SetColorTexture(c[1], c[2], c[3], 1) end
    p.ring:ClearAllPoints()
    p.ring:SetPoint("TOP", R.frame, "TOPLEFT", mid, 0)
    p.ring:Show()
    p.name:SetText(tostring(stops[k]))
    p.name:ClearAllPoints()
    p.name:SetPoint("TOP", R.frame, "TOPLEFT", mid, -R.RING - 2)
    p.name:SetWidth(cell - 4)
    p.name:Show()
    high = math.max(high, Height(p.name))
    if k < n then
      p.thread:ClearAllPoints()
      p.thread:SetPoint("LEFT", R.frame, "TOPLEFT", mid + R.RING / 2 + 3, -R.RING / 2)
      p.thread:SetWidth(math.max(1, cell - R.RING - 6))
      p.thread:Show()
    end
  end
  R.frame:SetSize(wide, R.RING + 2 + high)
  R.frame:Show()
  lay.placed = true
  lay.y = lay.y + R.RING + 2 + high + 4
end

parts.trip = Text(cardBody, "GameFontHighlightSmall", C.cyan)
ns.guideTripLine = parts.trip
function ui.ClassIcon(size)
  local file = Plain(select(2, Call(UnitClass, "player")))
  local c = type(file) == "string" and type(CLASS_ICON_TCOORDS) == "table" and CLASS_ICON_TCOORDS[file]
  if type(c) ~= "table" then return "" end
  size = size or 14
  return string.format("|TInterface\\GLUES\\CHARACTERCREATE\\UI-CHARACTERCREATE-CLASSES:%d:%d:0:0:256:256:%d:%d:%d:%d|t ",
    size, size, c[1] * 256, c[2] * 256, c[3] * 256, c[4] * 256)
end
function ui.ClassLine(s)
  if not s.cq then return nil end
  return ui.ClassIcon() .. ns.Rules.Line("heads", "class_quest")
end
function ui.TripLines(s, lay, hearthSaid)
  local lines = {}
  local class = ui.ClassLine(s)
  if class then lines[#lines + 1] = class end
  lines[#lines + 1] = ns.GuideLeadsLine(s)
  if s.why then lines[#lines + 1] = s.why end
  local live = not hearthSaid and ns.GuideTravel(s, "hearth")
  if live then lines[#lines + 1] = ns.GuideReasonWords("hearth", live) end
  parts.trip:SetText(table.concat(lines, "\n"))
  if #lines > 0 then lay.Place(parts.trip, nil, 3, ui.NOW_X) else parts.trip:Hide() end
end

function ui.RenderProgress(g, s, lay, colours)
  for k, b in ipairs(BossTrack(g, s) or {}) do
    lay.Rule()
    local r = BossRow(k)
    local color = b.down and C.muted or C.ivory
    local dot = b.now and C.gold or color
    r.dot:SetColorTexture(dot[1], dot[2], dot[3], 1)
    r.dot:ClearAllPoints()
    r.dot:SetPoint("TOPLEFT", cardBody, "TOPLEFT", 2, -lay.y - 4)
    r.dot:Show()
    r.name:SetText(b.name)
    r.name:SetTextColor(color[1], color[2], color[3])
    lay.Place(r.name, Height(r.name), 1, 14)
    if b.quests then
      r.quests:SetText(table.concat(b.quests, ", "))
      lay.Place(r.quests, Height(r.quests), 3, 14)
    end
  end
  local said = s.kind == "O" and ui.Said(s)
  local objs, from = Objectives(s)
  for k, o in ipairs(objs) do
    local r = ObjRow(k)
    local text = ns.ObjectiveTitle(o)
    r.text:SetText(said and RowText(s, text) or text)
    local finished = Plain(o.finished)
    r.text:SetTextColor(unpack(finished and C.muted or C.ivory))
    ShowObjective(r.left, r.bar, o, colours[from[k].id .. ":" .. from[k].k])
    lay.Place(r.text, nil, 2)
    lay.Place(r.bar, 4, 4)
  end
  ui.BagSlots(s, lay)
  ui.Timers(lay.Place)
end

function ui.BagSlots(s, lay)
  if s.kind ~= "O" then return end
  local nums = ns.lastStatus and ns.lastStatus.nums
  local free, objs = nums and nums.bagFree, {}
  for _, o in ipairs(Objectives(s)) do
    objs[#objs + 1] = { item = Plain(o.type) == "item", have = Plain(o.numFulfilled) or 0, need = Plain(o.numRequired) or 0,
                        finished = Plain(o.finished) and true or false }
  end
  local want = ns.Rules.Slots(objs, free)
  if want == 0 then return end
  local r = ObjRow(#objs + 1)
  r.text:SetText(ns.Rules.Line("heads", want == 1 and "bag_slot" or "bag_slots", { n = want }))
  r.text:SetTextColor(unpack(C.ivory))
  SayBadge(r.left, string.format("%d left", want - free), C.red)
  lay.Place(r.text, nil, 2)
  r.bar:SetStatusBarColor(C.red[1], C.red[2], C.red[3], 1)
  r.bar:SetMinMaxValues(0, want)
  r.bar:SetValue(free)
  lay.Place(r.bar, 4, 4)
end

function ui.RenderParty(party, lay, s)
  if not party then
    parts.partyLabel:Hide(); parts.party:Hide(); parts.door:Hide()
    return
  end
  local chips = {}
  for _, m in ipairs(party.members) do
    local c = ns.GroupChat and ns.GroupChat.CountsOf(m.guid, s)
    local have, need = m.on, m.of
    if c then have, need = c[1].have, c[1].need end
    chips[#chips + 1] = string.format("|cff%s%s|r %d/%d", CLASS_HEX[m.class] or "ffffff", m.name, have, need)
  end
  lay.Label(parts.partyLabel)
  parts.party:SetText(table.concat(chips, "   "))
  lay.Place(parts.party, Height(parts.party), 3, 44)
  local away = ns.GuideAtDoor and ns.GuideAtDoor()
  if away and #away > 0 then
    parts.door:SetText("You're at the door, waiting for " .. ns.AndList(away) .. ".")
    lay.Place(parts.door, Height(parts.door), 3)
  else
    parts.door:Hide()
  end
end

ui.THEN_AT = 0.32
function ui.RenderNext(g, i, lay)
  local rows = { { parts.next, parts.nextAt }, { parts.next2, parts.next2At } }
  local steps = ThenSteps(g, i)
  for k, row in ipairs(rows) do
    if not steps[k] then row[1]:Hide(); row[2]:Hide() end
  end
  if #steps == 0 then return parts.nextLabel:Hide() end
  lay.Rule()
  lay.Place(parts.nextLabel, nil, 3)
  for k, s in ipairs(steps) do
    local words, at = rows[k][1], rows[k][2]
    at:SetText(s.place or s.zone or "")
    local full = math.ceil(ns.PlainNumber(Call(at.GetUnboundedStringWidth, at))
      or ns.PlainNumber(Call(at.GetStringWidth, at)) or 0)
    local wide = math.min(math.floor(ui.BodyW() * ui.THEN_AT), full)
    if wide > 0 then
      at.box:ClearAllPoints()
      at.box:SetPoint("TOPRIGHT", cardBody, "TOPRIGHT", 0, -lay.y)
      at.box:SetWidth(wide)
      at:Show()
      UI.Line.Fit(at)
    else
      at:Hide()
    end
    words:SetText(NextWords(s))
    lay.Place(words, nil, 3, 0, wide > 0 and (wide + 8) or 0)
  end
end

ui.noteRows, ui.noteMore, ui.noteOpen, ui.GRIND = {}, {}, {}, { 1, 0.70, 0.28 }
ui.LATER_MOST = 3
ns.guideNoteRows, ns.guideNoteMore, ns.guideNoteOpen = ui.noteRows, ui.noteMore, ui.noteOpen
ui.HAND = "Interface\\CURSOR\\OpenHand"
ui.PASTED = "This card comes from the line you pasted. A /reload loads the epic's whole plan, with Park, Skip and the party."
function ui.GrindText()
  local level, before, i, short = ns.GuideGrind()
  if not (level or short) then return nil end
  local s = ns.GuideInfo().steps[i]
  local after = s.text ~= "" and (" (then " .. s.text .. ")") or ""
  if not level then
    local line = ns.Word("both.wall.skill", short)
    return line, line .. after
  end
  local line = before == 0 and ns.Word("both.wall.level", { level = level })
    or string.format("Grind to %d in %d step%s", level, before, before == 1 and "" or "s")
  local camp = ui.CampText(s.gc)
  return line, string.format("Grind to level %d %s%s", level, before == 0 and "now, because the next quests open at that level"
    or string.format("after the next %d step%s", before, before == 1 and "" or "s"), after) .. (camp and ". " .. camp or "")
end
function ui.CampText(camp)
  if type(camp) ~= "table" or type(camp.name) ~= "string" or camp.name == "" then return nil end
  local info = type(camp.zone) ~= "string" and camp.map and Call(C_Map.GetMapInfo, camp.map)
  local zone = type(camp.zone) == "string" and camp.zone or info and Plain(info.name)
  if type(zone) ~= "string" or zone == "" then return nil end
  return ns.Word("both.speed.grind.camp", { name = camp.name, zone = zone,
    mobs = ns.AndList(type(camp.mobs) == "table" and camp.mobs or {}), rate = ns.Auction.Num(tonumber(camp.perHour)) })
end
function ui.MissingText(g)
  local n, way, quests, names = #(g.missing or {}), 0, true, {}
  if n == 0 then return nil end
  for _, q in ipairs(g.missing) do
    local quest = type(q) ~= "table" and { name = q, kind = "thing" } or q
    if quest.onWay then way = way + 1 end
    if quest.kind and quest.kind ~= "quest" then quests = false end
    if quest.name then names[#names + 1] = tostring(quest.name) end
  end
  local them = n == 1 and "it" or "them"
  local what = quests and string.format("%d quest%s", n, n == 1 and "" or "s") or string.format("%d thing%s", n, n == 1 and "" or "s")
  return quests and "Some quests have no data yet" or "Some things have no data yet",
    string.format("Forever added %s, and the Index has no information yet on what opens %s. %s%s", what, them,
      way > 0 and string.format("The plan picks up %d of them on the way if a giver offers them. The rest are left out, "
        .. "and the addon takes one for you when a giver you talk to offers it.", way)
        or string.format("The plan leaves %s out, and the addon takes one for you when a giver you talk to offers it.", them),
      #names > 0 and " " .. (n == 1 and "It is " or "They are ") .. ns.AndList(names) .. "." or "")
end
function ui.LaterText(e)
  local text = tostring(type(e) == "table" and e.text or e)
  local what, wall = text:match("^(.-): (.+)$")
  if what then return "Later: " .. what, wall end
  return "Later: " .. text
end
local function NoteRow(k)
  local r = Text(cardBody, "GameFontHighlightSmall", C.ivory)
  local hit = CreateFrame("Frame", nil, cardBody)
  hit:EnableMouse(true)
  hit.line = hit:CreateTexture(nil, "ARTWORK")
  hit.line:SetHeight(1)
  hit.line:SetPoint("TOPLEFT", r, "BOTTOMLEFT", 0, -1)
  hit:SetScript("OnEnter", function(self)
    if SetCursor then SetCursor(ui.HAND) end
    GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
    GameTooltip:AddLine(self.label, C.gold[1], C.gold[2], C.gold[3], true)
    GameTooltip:AddLine(self.detail, C.ivory[1], C.ivory[2], C.ivory[3], true)
    GameTooltip:AddLine(self.onTip or (ui.noteOpen[self.key] and "Click to collapse it on the card." or "Click to open it on the card."),
      C.muted[1], C.muted[2], C.muted[3], true)
    GameTooltip:Show()
  end)
  hit:SetScript("OnLeave", function()
    if ResetCursor then ResetCursor() end
    GameTooltip:Hide()
  end)
  hit:SetScript("OnMouseUp", function(self)
    GameTooltip:Hide()
    if self.on then return self.on() end
    ui.noteOpen[self.key] = not ui.noteOpen[self.key] or nil
    ui.Render()
  end)
  r.hit = hit
  ui.noteMore[k] = Text(cardBody, "GameFontHighlightSmall", C.ivory)
  return r
end
function ui.SpeedGrindText(g)
  local sp = g.speed
  local grind, to = sp and type(sp.grind) == "table" and sp.grind, sp and tonumber(sp.upTo or sp.to)
  local level = Plain(Call(UnitLevel, "player"))
  if not (grind and to and tonumber(grind.xp)) or (level and level >= to) then return nil end
  local Num = ns.Auction.Num
  local fill = { xp = Num(tonumber(grind.xp)), to = to }
  local all, camp = ns.Word("both.speed.grind", fill), ui.CampText(grind)
  return ns.Word("both.speed.grind.short", fill), camp and all .. " " .. camp or all
end
ui.ROUGH_STEPS = { { 5400, 60, "min" }, { 129600, 3600, "h" }, { math.huge, 86400, "days" } }
function ui.RoughSpan(s)
  for _, step in ipairs(ui.ROUGH_STEPS) do
    if s < step[1] then return string.format("%d %s", math.floor(s / step[2] + 0.5), step[3]) end
  end
end
function ui.SpeedEtaText(g)
  local sp = type(g.speed) == "table" and g.speed or nil
  local eta, to = sp and tonumber(sp.eta), sp and tonumber(sp.upTo or sp.to)
  local level = Plain(Call(UnitLevel, "player")) or 0
  if not (eta and eta > 0 and to) or level >= to then return nil end
  return ns.Word("both.speed.eta", { time = ui.RoughSpan(eta), to = to })
end
function ui.ReachText(g)
  local r = g.reaches
  local to, last = r and tonumber(r.to), r and tonumber(r["end"])
  if not (to and last) or to >= last then return nil end
  return ns.Word("both.stretch.reaches", { to = to })
end
function ui.NoteLines(g, left)
  local lines = {}
  local function Add(words, color, detail, key, on, onTip) lines[#lines + 1] = { words, color, detail, key or words, on, onTip } end
  local reach = ui.ReachText(g)
  if reach then Add(reach, C.cyan, nil, "reaches") end
  local eta = ui.SpeedEtaText(g)
  if eta then Add(eta, C.cyan, nil, "speedeta") end
  if left then ui.PlanNotes(g, Add) end
  local grind, grindAll = ui.SpeedGrindText(g)
  if grind then Add(grind, ui.GRIND, grindAll, "speedgrind") end
  local later = g.later or {}
  for k = 1, math.min(#later, ui.LATER_MOST) do
    local e = later[k]
    local words, wall = ui.LaterText(e)
    local back = type(e) == "table" and e.back and tonumber(e.id)
    Add(words, wall and C.cyan or C.muted, wall, "later:" .. k,
      back and function() ns.Director.Replan(6, 0, { back }, e.quest) end, back and ns.Word("game.card.later-back") or nil)
  end
  if #later > ui.LATER_MOST then Add(string.format("and %d more later, listed on the page", #later - ui.LATER_MOST), C.muted) end
  return lines
end
function ui.PlanNotes(g, Add)
  if g.pasted then Add("From the line you pasted", C.cyan, ui.PASTED, "pasted") end
  local where = type(g.walks) == "table" and type(g.walks.where) == "string" and g.walks.where ~= "" and g.walks.where
  if where then
    Add(ns.Word("both.flights.walks", { where = where }), C.cyan, ns.Word("both.flights.how", { where = where }), "walks")
  end
  local p = not g.pasted and ns.GuideInstead and ns.GuideInstead.Pick()
  local grind, grindAll
  if p then
    grind, grindAll = ui.InsteadWord("questing", p), ui.InsteadWord("questing.detail", p)
  else
    grind, grindAll = ui.GrindText()
  end
  if grind then Add(grind, ui.GRIND, grindAll, "grind") end
  local missing, missingAll = ui.MissingText(g)
  if missing then Add(missing, C.cyan, missingAll, "missing") end
  for k, note in ipairs(g.notes or {}) do
    local brief = g.brief and g.brief[k]
    local short = type(brief) == "string" and brief ~= "" and brief
    Add(short and "Not planned: " .. short or "Not planned yet: " .. tostring(note), short and C.cyan or C.muted,
      short and tostring(note) or nil, "note:" .. k)
  end
  for _, name in ipairs(g.hidden or {}) do Add("Hidden by you: " .. tostring(name), C.muted) end
  for _, note in ipairs(g.ownNotes or {}) do
    Add((note.hidden and "Hidden by you: " or "Not planned yet: ") .. tostring(note.text), C.muted)
  end
end
function ui.RenderNotes(g, lay, left)
  local lines = ui.NoteLines(g, left)
  for k = #lines + 1, #ui.noteRows do ui.noteRows[k]:Hide(); ui.noteRows[k].hit:Hide(); ui.noteMore[k]:Hide() end
  for k, line in ipairs(lines) do
    ui.noteRows[k] = ui.noteRows[k] or NoteRow(k)
    local r, more = ui.noteRows[k], ui.noteMore[k]
    r:SetText(line[1])
    r:SetTextColor(unpack(line[2]))
    local open = line[3] and ui.noteOpen[line[4]]
    lay.Place(r, nil, open and 2 or 3)
    if line[3] then
      local w = math.min(r:GetStringWidth() or 0, lay.Width())
      r.hit.label, r.hit.detail, r.hit.key, r.hit.on, r.hit.onTip = line[1], line[3], line[4], line[5], line[6]
      r.hit:ClearAllPoints()
      r.hit:SetPoint("TOPLEFT", r, "TOPLEFT")
      r.hit:SetSize(w, Height(r) + 2)
      r.hit.line:SetWidth(w)
      r.hit.line:SetColorTexture(line[2][1], line[2][2], line[2][3], 0.9)
      r.hit:Show()
    else
      r.hit:Hide()
    end
    more:SetText(open and line[3] or "")
    more:SetTextColor(unpack(C.ivory))
    if open then lay.Place(more, nil, 4, 10) else more:Hide() end
  end
end

ui.parked = CreateFrame("Frame", nil, cardBody)
ui.parked.text = Text(ui.parked, "GameFontHighlightSmall", C.cyan)
ui.parked.text:SetPoint("TOPLEFT")
ui.parked:EnableMouse(true)
ui.parked:SetScript("OnEnter", function(self)
  GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
  GameTooltip:AddLine("Parked, still to do", C.gold[1], C.gold[2], C.gold[3])
  for _, q in ipairs(ns.GuideParked()) do
    GameTooltip:AddLine(q.name, C.ivory[1], C.ivory[2], C.ivory[3], true)
    if #q.holds > 0 then GameTooltip:AddLine("  This quest holds back " .. ns.AndList(q.holds) .. ".", C.muted[1], C.muted[2], C.muted[3], true) end
  end
  GameTooltip:AddLine("Click a quest's row in the Steps list to put that quest back in the guide now.", C.muted[1], C.muted[2], C.muted[3], true)
  GameTooltip:Show()
end)
ui.parked:SetScript("OnLeave", function() GameTooltip:Hide() end)
ns.guideParkedLine = ui.parked
function ui.RenderParked(lay)
  local n = #ns.GuideParked()
  if n == 0 then return ui.parked:Hide() end
  ui.parked.text:SetText("Parked: " .. n)
  ui.parked:SetSize(ui.BodyW(), 14)
  lay.Place(ui.parked, 14, 4)
end

function ui.RenderButtons(g, party, lay, i)
  local cur = not g.pasted and g.cur and g.steps[g.cur]
  local buttons = { stepsButton }
  if cur and cur.kind ~= "S" and g.state[g.cur] ~= G.PARKED then buttons[#buttons + 1] = parkButton end
  if cur and cur.kind == "S" and cur.key then buttons[#buttons + 1] = ui.skipButton end
  if cur and ns.Arbiter.MayPutOff(cur) and not ns.Arbiter.PutOffWhy(cur) then
    buttons[#buttons + 1] = ui.laterButton
  end
  local I = not g.pasted and ns.GuideInstead
  if I and I.Pick() then
    buttons[#buttons + 1] = ui.grindButton
  elseif I and I.Offer() then
    buttons[#buttons + 1] = ui.insteadButton
  end
  local aside = ns.DirectorButton and ns.DirectorButton(cur, g, cardBody)
  if aside then buttons[#buttons + 1] = aside end
  if party and #party.share > 0 then
    shareButton.label:SetText(#party.share > 1 and ("Share " .. #party.share) or "Share")
    buttons[#buttons + 1] = shareButton
  end
  ui.lfgFor = ns.Lfg.Next(g, i)
  if ui.lfgFor then buttons[#buttons + 1] = ui.lfgButton end
  parkButton:Hide(); shareButton:Hide(); ui.skipButton:Hide(); ui.lfgButton:Hide(); ui.laterButton:Hide()
  ui.insteadButton:Hide(); ui.grindButton:Hide()
  local more = UI.LayKeys(buttons, cardBody, 0, lay.y, ui.BodyW(), #buttons > 3 and 66 or 88, #buttons > 3 and 4 or 6,
    ui.BUTTONS_H)
  stepsButton:SetSelected(listFor == "card")
  lay.y = lay.y + more + ui.BUTTONS_H
  return more
end
ui.BUTTONS_H = 28

function ui.RenderList(g, owner, from)
  owner = owner or "card"
  if listFor ~= owner then return ui.ShutList(owner) end
  local opening = not list:IsShown() or list.owner ~= owner
  ui.PlaceList(owner, from or card)
  list.owner = owner
  list:Show()
  local ours = owner == "card"
  local level = Plain(Call(UnitLevel, "player")) or 0
  for k, st in ipairs(g.steps) do
    local r = ListRow(k)
    local state, here = g.state[k], k == g.cur
    local hold, color = ListHold(st, state, level)
    r.back:SetColorTexture(unpack(k % 2 == 0 and C.row or C.panel))
    if here or state == G.DONE then
      local tint = here and C.gold or C.green
      r.mark:SetTexture(here and LIST_ARROW or LIST_TICK)
      r.mark:SetVertexColor(tint[1], tint[2], tint[3])
      r.mark:Show()
    else
      r.mark:Hide()
    end
    r.icon:SetTexture(StepIcon(st))
    local tag = here and "You are here" or hold
    r.tag:SetText(tag and tag:upper() or "")
    local tc = here and C.gold or color
    r.tag:SetTextColor(tc[1], tc[2], tc[3])
    r.mark.word, r.tag.word = here and "here" or state == G.DONE and "done" or nil, tag
    r.parked = ours and state == G.PARKED
    r.aside = ours and not g.pasted and (state == G.WAIT or state == G.TODO) and ns.Drawer and ns.Drawer.CanBackground(st) or nil
    local why = state ~= G.SKIPPED and g.why[k]
    local detail = {}
    if why then detail[#detail + 1] = why:sub(1, 1):upper() .. why:sub(2) end
    detail[#detail + 1] = ns.GuideLeadsLine(st)
    local _, _, nestedTip = ns.GuideNestedLines(st)
    detail[#detail + 1] = nestedTip
    detail[#detail + 1] = ns.GuideNoRouteLine(st, state)
    detail[#detail + 1] = st.mv
    r.detail = #detail > 0 and table.concat(detail, "\n") or nil
    r.text:SetText((nestedTip and ui.Icon(ui.WARN_ART) or "") .. st.text .. (st.group and "  (group quest)" or ""))
    r.text:SetTextColor(color[1], color[2], color[3])
    r:Show()
  end
  for k = #g.steps + 1, #listRows do listRows[k]:Hide() end
  local pick = ui.asidePick and listRows[ui.asidePick]
  if not (pick and pick.aside) then ui.asidePick, pick = nil, nil end
  if ns.DirectorRowButton then ns.DirectorRowButton(pick, pick and g.steps[ui.asidePick]) end
  if opening then
    listScroll:Reset(#g.steps * LIST_ROW)
    listScroll:ScrollTo(((g.cur or 1) - 3) * LIST_ROW)
  else
    listScroll:Fit(#g.steps * LIST_ROW)
  end
end

function ui.Draw()
  local g = Epic()
  if not g or (g.pasted and g.hidden) or (not g.pasted and ns.GuideSaved().hiddenFor == g.version) then
    card:Hide(); toast:Hide(); ui.ShutList("card")
    return ui.Follow()
  end
  if not card:IsShown() then ui.ChooseArt() end
  card:Show()
  ui.Follow()
  local s, i = Shown(g)
  ui.RenderHead(g, s, i)
  local along = s and ui.AlongShown(g, i) or {}
  local colours = ui.RowColours(g, s, along)
  ui.still = combatFolded and (not ns.Options or ns.Options().card.foldInCombat) and true or false
  local open = not folded and not ui.still
  local top = ui.Stages(g, open)
  cardBody:SetShown(open)
  ui.cardOpen = open
  if not open then
    card:SetHeight(HEAD_H + 2)
    ui.SizeArt()
    ui.ShutList("card")
    return
  end
  local faceBottom = ui.RenderFace(g, s)
  local lay = ui.Layout(faceBottom)
  for _, r in ipairs(objRows) do r.text:Hide(); r.left:Hide(); r.bar:Hide() end
  for _, r in ipairs(bossRows) do r.dot:Hide(); r.name:Hide(); r.quests:Hide() end
  ui.Timers()
  ui.Careful()
  ui.Along()
  ui.Chores(g)
  ui.easyButton:Hide()
  ui.dareButton:Hide(); ui.dareLine:Hide()
  local party = ns.GuideParty and ns.GuideParty()
  if ns.DirectorCardLine then ns.DirectorCardLine(lay, cardBody) end
  if not s then
    parts.kind:Hide(); parts.kindOn = nil; parts.page:Hide(); parts.money:Hide(); parts.where:Hide(); parts.why:Hide()
    parts.forQuest:Hide(); parts.reason:Hide(); parts.reasonRing:Hide(); ui.Route(); parts.flash:Hide(); parts.trip:Hide()
    parts.nestedMark:Hide(); parts.nestedShort:Hide(); parts.nestedLong:Hide()
    if parts.group then parts.group:Hide() end
    if parts.tuned then parts.tuned:Hide() end
    if parts.dead then parts.dead:Hide() end
    for _, r in ipairs(ui.spellRows) do r:Hide() end
    parts.nextLabel:Hide(); parts.partyLabel:Hide(); parts.party:Hide(); parts.door:Hide()
    for _, fs in ipairs({ parts.next, parts.nextAt, parts.next2, parts.next2At }) do fs:Hide() end
    parts.name:SetText("All done")
    lay.Place(parts.name, nil, 6)
  else
    ui.RenderStep(g, s, i, lay)
    lay.Part()
    ui.RenderProgress(g, s, lay, colours)
    lay.Part()
    ui.Chores(g, lay, true)
    lay.Part()
    ui.Along(along, colours, lay.Place, lay.Width(), g)
    lay.Part()
    ui.Chores(g, lay, false)
    lay.Part()
    ui.RenderParty(party, lay, s)
    lay.Part()
    ui.RenderNext(g, i, lay)
  end
  ui.KeepQuestText()
  lay.Part()
  ui.RenderNotes(g, lay, s ~= nil)
  ui.RenderParked(lay)
  lay.y = math.max(lay.y, faceBottom)
  local around = HEAD_H + 1 + top + ui.BUTTONS_H + 6
  size.shown = around + lay.y
  lay.y = math.max(lay.y, (size.h or 0) - around)
  size.shown = size.shown + ui.RenderButtons(g, party, lay, i)
  cardBody:SetHeight(lay.y)
  card:SetHeight(HEAD_H + 1 + top + lay.y + 6)
  ui.SizeArt()
  ui.RenderList(g)
end
function ui.Render()
  card:SetWidth(size.w)
  cardBody:SetWidth(ui.BodyW())
  ui.Draw()
  for _, fs in ipairs(ui.lines) do UI.Line.Measure(fs) end
end
ns.CardRender = function() ui.Render() end

card:SetScript("OnHide", function() if ui.textBox then ui.textBox:Hide() end end)

local cardTick, cardFull = 0, 0
ns.OnTick(card, "the epic card", nil, function(_, dt)
  cardTick, cardFull = cardTick + dt, cardFull + dt
  for _, fs in ipairs(ui.lines) do UI.Line.Step(fs, dt, ui.still) end
  if (ui.flashLeft or 0) > 0 then ui.FlashTick(dt) end
  if toastLeft > 0 then
    toastLeft = toastLeft - dt
    toast:SetAlpha(math.max(0, math.min(1, toastLeft)))
    if toastLeft <= 0 then toast:Hide() end
  end
  if cardTick < 0.25 then return end
  cardTick = 0
  if cardFull >= 1 then cardFull = 0; return ui.Render() end
  local g = Epic()
  local s = g and Shown(g)
  if s and parts.where:IsShown() then parts.where:SetText(ui.WhoWhere(g, s)) end
end)

ns.On({ "PLAYER_REGEN_DISABLED", "PLAYER_REGEN_ENABLED" }, function(event)
  combatFolded = event == "PLAYER_REGEN_DISABLED"
  ui.Render()
end)

local told = nil
ns.OnGuide(function(what, arg)
  local g = ns.GuideInfo()
  if what == "toast" then return Toast(arg) end
  if what == "done" and g and g.steps[arg] then
    local s = g.steps[arg]
    if s.kind == "O" then Toast("Done: " .. (s.name or s.text)) elseif s.kind == "D" then Toast((s.name or "the dungeon") .. " done") end
  end
  if what == "loaded" then
    local sv = ns.GuideSaved()
    if type(sv.scale) == "number" then
      sv.size = sv.scale > 1 and { w = math.min(WIDE_MOST, math.floor(CARD_W * sv.scale + 0.5)) } or nil
      if type(sv.pos) == "table" and tonumber(sv.pos[3]) and tonumber(sv.pos[4]) then
        sv.pos[3], sv.pos[4] = sv.pos[3] * sv.scale, sv.pos[4] * sv.scale
      end
      sv.scale = nil
    end
    local pos, kept = sv.pos, type(sv.size) == "table" and sv.size or {}
    size.w, size.h = CARD_W, nil
    CardSize(kept.w, kept.h)
    if type(pos) == "table" and pos[1] == "TOPLEFT" and not InCombatLockdown() then
      card:ClearAllPoints()
      card:SetPoint(pos[1], UIParent, pos[2] or pos[1], pos[3] or 0, pos[4] or 0)
    end
    if ui.PlaceCompass then ui.PlaceCompass() end
  end
  if ns.guideOther and told ~= ns.guideOther then
    told = ns.guideOther
    ns.Print("The quest epic in the Index's table belongs to " .. ns.guideOther .. ". Start a quest epic on the page for this character, then /reload.")
  end
  ui.Render()
end)

local toldHow = false
function ns.ToggleGuideCard(show, command)
  local sv = ns.GuideSaved()
  local g = ns.GuideInfo()
  local pasted = not g and ns.PastedGuide and ns.PastedGuide()
  if show == nil then show = not card:IsShown() end
  if pasted then pasted.hidden = not show else sv.hiddenFor = not show and g and g.version or nil end
  ns.epicDirty = true
  if command and (not show or g or pasted) then
    ns.Print(ns.SwitchWords(ns.Word("game.chat.switch.name.card"), show, "guide"))
  elseif not show and (g or pasted) and not toldHow then
    toldHow = true
    ns.Print("The quest epic's card is hidden. Click the blue arrow or the add-on button, or type /ioa guide, to bring the card back.")
  end
  if show and not (ns.GuideInfo() or pasted) then
    ns.Print("No quest epic is running. Start a quest epic on the page and /reload, or type /ioa guide start.")
  end
  ui.Render()
end

function ns.ResetGuideCard()
  if InCombatLockdown() then return ns.Print("The card's spot is reset after the fight, because the keys beside the card can't move during a fight.") end
  ns.GuideSaved().pos = nil
  card:ClearAllPoints()
  card:SetPoint("TOPRIGHT", UIParent, "TOPRIGHT", CARD_X, CARD_Y)
  if ns.PlaceGuideKeys then ns.PlaceGuideKeys() end
  ns.Print("The quest epic's card is back at its first spot.")
end

local side = { wins = {}, W = 240, HEAD = 30, PAD = 8, GAP = 8, LOWER = 110 }

function side.Kept(g)
  local sv = ns.GuideSaved()
  sv.sideWins = sv.sideWins or {}
  local k = tostring(g.line or g.key)
  sv.sideWins[k] = sv.sideWins[k] or {}
  return sv.sideWins[k]
end

function side.Window(slot)
  if side.wins[slot] then return side.wins[slot] end
  local w = Box(UIParent, C.bg, C.edge, "MEDIUM")
  w:SetSize(side.W, side.HEAD)
  w:SetMovable(true)
  w:SetClampedToScreen(true)
  w:EnableMouse(true)
  w:Hide()
  local head = CreateFrame("Frame", nil, w)
  head:SetPoint("TOPLEFT", 1, -1)
  head:SetPoint("TOPRIGHT", -1, -1)
  head:SetHeight(side.HEAD - 2)
  head:EnableMouse(true)
  head:RegisterForDrag("LeftButton")
  head:SetScript("OnDragStart", function() w:StartMoving() end)
  head:SetScript("OnDragStop", function()
    w:StopMovingOrSizing()
    local left, top = w:GetLeft(), w:GetTop()
    if not (left and top and w.g) then return end
    side.Kept(w.g).pos = { left, top }
    side.Place(w, 1)
    ui.RenderList(w.g, w.g.slot, w)
  end)
  w.icon = head:CreateTexture(nil, "ARTWORK")
  w.icon:SetSize(20, 20)
  w.icon:SetPoint("LEFT", 6, 0)
  w.fold = FlatButton(head, "-", 20, function()
    if not w.g then return end
    local kept = side.Kept(w.g)
    kept.folded = not kept.folded or nil
    side.Render()
  end)
  w.fold:SetSize(20, 20)
  w.close = FlatButton(head, "x", 20, function() if w.g and ns.SideClose then ns.SideClose(w.g.slot) end end)
  w.close:SetSize(20, 20)
  w.close:SetPoint("RIGHT", -4, 0)
  w.fold:SetPoint("RIGHT", w.close, "LEFT", -4, 0)
  w.title = Text(head, "GameFontNormal", C.gold)
  w.title:SetPoint("LEFT", w.icon, "RIGHT", 6, 0)
  w.title:SetPoint("RIGHT", w.fold, "LEFT", -6, 0)
  w.head = head
  local wide = side.W - side.PAD * 2 - 22
  w.kind = w:CreateTexture(nil, "ARTWORK")
  w.kind:SetSize(ui.NOW_ICON, ui.NOW_ICON)
  w.kind:SetPoint("TOPLEFT", head, "BOTTOMLEFT", side.PAD - 1, -4)
  w.step = Text(w, "GameFontHighlight", C.ivory)
  w.step:SetPoint("TOPLEFT", w.kind, "TOPRIGHT", 4, -3)
  w.step:SetWidth(wide)
  w.who = Text(w, "GameFontNormalSmall", C.muted)
  w.who:SetPoint("TOPLEFT", w.step, "BOTTOMLEFT", 0, -3)
  w.who:SetWidth(wide)
  w.reason = Text(w, "GameFontNormalSmall", C.cyan)
  w.reason:SetPoint("TOPLEFT", w.who, "BOTTOMLEFT", 0, -3)
  w.reason:SetWidth(wide)
  w.why = Text(w, "GameFontNormalSmall", C.yellow)
  w.why:SetPoint("TOPLEFT", w.reason, "BOTTOMLEFT", 0, -3)
  w.why:SetWidth(wide)
  w.next = FlatButton(w, ns.Word("game.card.next-steps"), 100, function() if w.g then ui.ToggleList(w.g.slot) end end)
  w.next:SetPoint("BOTTOMLEFT", side.PAD, side.PAD)
  w.skip = FlatButton(w, ns.Word("game.card.skip"), 88, function()
    if w.g and w.g.cur then ns.GuideSkip(w.g.cur, w.g) end
  end)
  w.skip:SetPoint("LEFT", w.next, "RIGHT", 6, 0)
  ns.OnTick(w, "a profession epic's window", 0.5, function() side.Who(w) end)
  side.wins[slot] = w
  return w
end

function side.Place(w, i)
  local pos = side.Kept(w.g).pos
  w:ClearAllPoints()
  if type(pos) == "table" and tonumber(pos[1]) and tonumber(pos[2]) then
    return w:SetPoint("TOPLEFT", UIParent, "BOTTOMLEFT", pos[1], pos[2])
  end
  local x, down = card:GetCenter(), -(i - 1) * side.LOWER
  if x and x < UIParent:GetWidth() / 2 then w:SetPoint("TOPLEFT", card, "TOPRIGHT", side.GAP, down)
  else w:SetPoint("TOPRIGHT", card, "TOPLEFT", -side.GAP, down) end
end

function side.Who(w)
  local g = w.g
  local s = g and g.cur and g.steps[g.cur]
  if not s then return end
  local t = ns.TrackTarget(g.slot)
  local yards = t and ui.ArrowWhere(t, ns.PlayerWorldPos())
  local who = WhoText(s)
  if who == "" then who = nil end
  w.who:SetText((who and yards) and (who .. "  |  " .. yards) or who or yards or "")
  local high = w.who:GetStringHeight()
  if w.whoHigh and high ~= w.whoHigh then w.whoHigh = high; return side.Render() end
  w.whoHigh = high
end

function side.Waiting(g)
  for k = 1, #g.steps do
    if g.state[k] == G.WAIT or g.state[k] == G.BLOCKED then return g.steps[k] end
  end
end

function side.Render()
  for _, w in pairs(side.wins) do w.g = nil end
  for i, g in ipairs(ns.SideGuides and ns.SideGuides() or {}) do
    local w = side.Window(g.slot)
    w.g = g
    local kept = side.Kept(g)
    local mark = g.look and UI.MARKS[g.look]
    w.icon:SetTexture(mark and mark.art or ICON)
    w.title:SetText((g.key:find("^craft:") and g.name) or g.prof or g.name)
    w.fold.label:SetText(kept.folded and "+" or "-")
    local open, s = not kept.folded, g.cur and g.steps[g.cur]
    local shown = s or side.Waiting(g)
    w.kind:SetShown(open and shown ~= nil)
    w.step:SetShown(open)
    w.who:SetShown(open and s ~= nil)
    w.why:SetShown(open)
    w.reason:SetShown(open)
    w.next:SetShown(open)
    w.next:SetSelected(listFor == g.slot)
    w.skip:SetShown(open and s ~= nil and s.key ~= nil and ns.SaleChore(s))
    local headH = math.max(side.HEAD, (w.title:GetStringHeight() or 14) + 14)
    w.head:SetHeight(headH - 2)
    local high = headH
    if open then
      if shown then w.kind:SetTexture(StepIcon(shown)) end
      w.step:SetText(shown and ((shown.text ~= "" and shown.text) or shown.name) or ns.Word("game.card.side-done"))
      w.reason:SetText(shown and ns.GuideReasonLine(shown, g.state[shown.i]) or "")
      w.reason:SetShown(open and (w.reason:GetText() or "") ~= "")
      w.why:SetText(shown and ns.GuideWhyLine(g.state[shown.i], g.why[shown.i]) or "")
      w.whoHigh = nil
      side.Who(w)
      local function Said(fs) return (fs:GetText() or "") ~= "" and (fs:GetStringHeight() or 0) + 3 or 0 end
      high = headH + 8 + math.max(ui.NOW_ICON, (w.step:GetStringHeight() or 14) + 3)
        + (s and (w.who:GetStringHeight() or 0) + 3 or 0) + Said(w.reason) + Said(w.why) + 6 + w.next:GetHeight()
        + side.PAD
    end
    w:SetHeight(high)
    side.Place(w, i)
    w:Show()
    if open then ui.RenderList(g, g.slot, w) else ui.ShutList(g.slot) end
  end
  for slot, w in pairs(side.wins) do
    if not w.g then
      w:Hide()
      ui.ShutList(slot)
      if listFor == slot then listFor = nil end
    end
  end
end
ns.SideWindowsRender = side.Render
ns.sideWindows = side.wins
function ns.SideWindowOpen(slot)
  for _, g in ipairs(ns.SideGuides and ns.SideGuides() or {}) do
    if g.slot == slot then side.Kept(g).folded = nil end
  end
  side.Render()
end

IndexOfAzerothGuideCard_Toggle = function() ns.ToggleGuideCard() end
BINDING_NAME_INDEXOFAZEROTH_GUIDE = "Show or hide the quest epic's card"

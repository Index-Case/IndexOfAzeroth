-- The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
local ADDON, ns = ...

local PlainNumber, PlainText = ns.PlainNumber, ns.PlainText

local F = {}
ns.AuctionatorFeed = F

F.START = 5
F.WAIT_STEP = 5
F.WAIT_TRIES = 6
F.READ_STEP = 500
F.WRITE_STEP = 200
local DAY = 86400

local function Parts()
  local atr = Auctionator
  local db, consts = atr.Database, atr.Constants
  if type(db) ~= "table" or type(consts) ~= "table" then return nil end
  local zero = PlainNumber(consts.SCAN_DAY_0)
  if not zero or type(db.SetPrice) ~= "function" or type(db.GetPriceAge) ~= "function" then return nil end
  local suffixes = consts.IsForever == true and type(atr.Utilities) == "table" and atr.Utilities.SuffixBonusIDs
  return db, zero, type(suffixes) == "table" and suffixes or nil
end

local function SuffixKey(id, bonus, suffixes)
  local found
  for b in bonus:gmatch("%d+") do
    local index = suffixes[tonumber(b)]
    if index ~= nil then
      if found then return nil end
      found = index
    end
  end
  return found and ("gr:" .. id .. ":" .. tostring(found)) or nil
end

local function Newer(db, key, seen, zero, today)
  local ok, age = pcall(db.GetPriceAge, db, key)
  if not ok then return false end
  age = PlainNumber(age)
  if not age then return true end
  return seen ~= nil and math.floor((seen - zero) / DAY) > today - age
end

local function Work(h, db, zero, suffixes)
  local price, seen, n = {}, {}, 0
  local function Put(key, p, at)
    if price[key] == nil or p < price[key] then price[key], seen[key] = p, at end
  end
  for _, part in ipairs(h) do
    for key, v in pairs(part) do
      local at = v % h.n
      local p, when = math.floor((v - at) / h.n), h.at[at]
      local id, bonus = tostring(key):match("^(%d+):?(.*)$")
      if id and p > 0 then
        Put(id, p, when)
        local gr = bonus ~= "" and suffixes and SuffixKey(id, bonus, suffixes)
        if gr then Put(gr, p, when) end
      end
      n = n + 1
      if n % F.READ_STEP == 0 then coroutine.yield() end
    end
  end
  local today = math.floor((time() - zero) / DAY)
  n = 0
  for key, p in pairs(price) do
    if Newer(db, key, seen[key], zero, today) then
      local ok, err = pcall(db.SetPrice, db, key, p)
      if not ok then return false, err end
      F.written = F.written + 1
    else
      F.kept = F.kept + 1
    end
    n = n + 1
    if n % F.WRITE_STEP == 0 then coroutine.yield() end
  end
  return true
end

local function Fail()
  F.state = "failed"
  F.runner:Hide()
  local ok, state = pcall(function() return Auctionator.State end)
  local version = ok and type(state) == "table" and PlainText(state.CurrentVersion) or ""
  if type(IndexOfAzerothDB) ~= "table" then IndexOfAzerothDB = {} end
  if IndexOfAzerothDB.auctionatorFeedSaid == version then return end
  IndexOfAzerothDB.auctionatorFeedSaid = version
  ns.Print(ns.Word("game.auction.feed.failed"))
end

F.runner = CreateFrame("Frame")
F.runner:Hide()
ns.OnTick(F.runner, ns.Word("game.auction.feed.error"), nil, function()
  if not F.work then return F.runner:Hide() end
  if not ns.Options().general.feedAuctionator then
    F.state, F.work = "off", nil
    F.runner:Hide()
    return
  end
  local ok, fine, err = coroutine.resume(F.work)
  if not ok then
    F.state = "failed"
    F.runner:Hide()
    ns.Report(ns.Word("game.auction.feed.error"), fine)
  elseif fine == false then
    F.lastError = tostring(err)
    Fail()
  elseif coroutine.status(F.work) == "dead" then
    F.state, F.work = "done", nil
    F.runner:Hide()
  end
end)

function F.Try()
  if F.state == "running" or F.state == "done" or F.state == "failed" then return end
  if not ns.Options().general.feedAuctionator or type(Auctionator) ~= "table" then return end
  local h = ns.Auction.IndexHouse()
  if type(h) ~= "table" or type(h.at) ~= "table" or not PlainNumber(h.n) then return end
  local ok, db, zero, suffixes = pcall(Parts)
  if not (ok and db) then
    F.tries = (F.tries or 0) + 1
    if F.tries >= F.WAIT_TRIES then return Fail() end
    F.state = "waiting"
    return F.Later(F.WAIT_STEP)
  end
  F.state, F.written, F.kept = "running", 0, 0
  F.work = coroutine.create(function() return Work(h, db, zero, suffixes) end)
  F.runner:Show()
end

function F.Later(seconds)
  if F.pending then return end
  F.pending = true
  C_Timer.After(seconds, function()
    F.pending = false
    local ok, err = pcall(F.Try)
    if not ok then ns.Report(ns.Word("game.auction.feed.error"), err) end
  end)
end

ns.On("PLAYER_LOGIN", function() F.Later(F.START) end)
ns.On("ADDON_LOADED", function(_, name) if name == "Auctionator" then F.Later(F.START) end end)
ns.OnOptions(function()
  if F.state == "off" then F.state = nil end
  F.Later(0)
end)

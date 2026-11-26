from dotenv import load_dotenv
from discord.ext import commands
import aiohttp, math, discord, re
from aiohttp import web
from urllib.parse import quote
from collections import Counter
import asyncio
import datetime, json, os
try:
    from zoneinfo import ZoneInfo
except ModuleNotFoundError:
    ZoneInfo = None
from critical import *

load_dotenv()

# =========================
# 환경변수
# =========================
TOKEN = os.getenv("DISCORD_TOKEN")
LOSTARK_API_KEY = os.getenv("LOSTARK_API_KEY")

if not TOKEN:
    raise ValueError("DISCORD_TOKEN 환경변수가 없습니다.")

if not LOSTARK_API_KEY:
    raise ValueError("LOSTARK_API_KEY 환경변수가 없습니다.")

# =========================
# 디스코드 봇 기본 설정
# =========================
intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="/", intents=intents)

TARGET_CHANNEL = 1556979634141265995
SCHEDULE_CHANNEL = 1556979634141265995
ALERT_CHANNEL = int(os.getenv("DISCORD_ALERT_CHANNEL_ID", str(SCHEDULE_CHANNEL)))
CRON_PORT = int(os.getenv("CRON_PORT", "8080"))
CRON_SECRET = os.getenv("CRON_SECRET", "")
try:
    KST = ZoneInfo("Asia/Seoul")
except Exception:
    KST = datetime.timezone(datetime.timedelta(hours=9))

async def send_alert_message(text: str):
    if not bot.is_ready():
        try:
            await bot.wait_until_ready()
        except Exception as e:
            print(f"[send_alert_message] 봇 준비 대기 실패: {e}")
            return False

    channel = bot.get_channel(ALERT_CHANNEL)
    if channel is None:
        try:
            channel = await bot.fetch_channel(ALERT_CHANNEL)
        except Exception as e:
            print(f"[send_alert_message] 채널 {ALERT_CHANNEL} 조회 실패: {e}")
            channel = None

    if channel is None:
        print(f"[send_alert_message] 채널 {ALERT_CHANNEL}를 찾을 수 없습니다.")
        return False

    try:
        await channel.send(text)
        return True
    except Exception as e:
        print(f"[send_alert_message] 메시지 전송 실패: {e}")
        return False

async def handle_cron_request(request):
    if CRON_SECRET:
        auth_header = request.headers.get("Authorization", "")
        auth_query = request.query.get("secret", "")
        if auth_header not in {f"Bearer {CRON_SECRET}", CRON_SECRET} and auth_query != CRON_SECRET:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)

    if request.method == "GET":
        text = request.query.get("message", "⏰ 30분마다 크론 요청이 도착했습니다.")
    else:
        try:
            payload = await request.json()
        except Exception:
            payload = {}
        text = payload.get("message") or payload.get("text") or "⏰ 30분마다 크론 요청이 도착했습니다."

    await send_alert_message(text)
    return web.json_response({"ok": True, "message": text})

async def start_http_server():
    app = web.Application()
    app.router.add_route("*", "/cron/awake", handle_cron_request)
    app.router.add_route("*", "/cron/wakeup", handle_cron_request)
    app.router.add_route("*", "/health", lambda request: web.json_response({"ok": True}))

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=CRON_PORT)
    await site.start()
    print(f"[cron] HTTP 서버 시작: 0.0.0.0:{CRON_PORT}")


count_4 = 0
count_last = 0

TARGET_4 = 4
TARGET_LAST = 4

# =========================
# 공통 헤더
# =========================
def get_auth_headers():
    return {
        "accept": "application/json",
        "authorization": f"bearer {LOSTARK_API_KEY}"
    }

def get_json_headers():
    return {
        "accept": "application/json",
        "authorization": f"bearer {LOSTARK_API_KEY}",
        "content-type": "application/json"
    }

# =========================
# 봇 이벤트
# =========================
@bot.event
async def on_ready():
    await bot.tree.sync()
    print("봇 로그인 완료")

@bot.event
async def on_message(message):
    if message.author.bot:
        return

    content = message.content
    print(f"DEBUG on_message called: {content} from {message.author}")

    if content.startswith("/치적 "):
        await handle_crit(message, content)
        return

    if content.startswith("/유각"):
        await handle_engraving(message, content)
        return

    if content == "/보석":
        await handle_gem(message, content)
        return

    if re.match(r"^/\d+ (3|4|8)$", content):
        await handle_auction(message, content)
        return

    if re.match(r"^/.+ (4막|종막)$", content):
        await handle_raid(message, content)
        return

    if content == "/현황":
        await handle_status(message, content)
        return

    if content == "/초기화":
        await handle_reset(message, content)
        return

    if content == "/혜진":
        await handle_misc(message, content)
        return

    if re.match(r"^/[A-Za-z가-힣0-9_]{2,20}$", content):
        if content not in {"/보석", "/현황", "/초기화", "/혜진", "/유각", "/남은시간"}:
            await handle_armory(message, content)
            return

    return True

# =========================
# 명령 처리
# =========================
async def handle_crit(message, content):
    parts = content.split()
    if len(parts) != 2:
        await message.channel.send("❌ 사용법: /치적 캐릭터이름")
        return False

    char_name = parts[1]

    try:
        char_class = get_character_class(char_name)
        crit_stat = get_crit_stat(char_name)
        stat_crit = crit_from_stat(crit_stat)
        engraving_crit = get_engraving_crit(char_name)
        ark_data = get_arkpassive_data(char_name)
        arkpassive_crit = get_arkpassive_crit(ark_data, char_class)
        accessory_crit, bracelet_crit = get_accessory_bracelet_crit(char_name)

        total = stat_crit + engraving_crit + arkpassive_crit + bracelet_crit + accessory_crit

        if char_class in ["건슬링어", "기상술사", "데빌헌터", "스트라이커", "배틀마스터", "아르카나"]:
            total += 10
            msg = (
                f"📊 {char_name} ({char_class}) 치명률\n"
                f"시너지: 10%\n"
                f"스탯 치적: {round(stat_crit, 2)}%\n"
                f"각인 치적: {engraving_crit}%\n"
                f"팔찌 치적: {bracelet_crit}%\n"
                f"악세 치적: {round(accessory_crit, 2)}%\n"
                f"아크패시브 치적: {arkpassive_crit}%\n"
                f"총 치적: {round(total, 2)}%"
            )
            await message.channel.send(msg)
            return True

        msg = (
            f"📊 {char_name} ({char_class}) 치명률\n"
            f"스탯 치적: {round(stat_crit, 1)}%\n"
            f"각인 치적: {engraving_crit}%\n"
            f"팔찌 치적: {bracelet_crit}%\n"
            f"악세 치적: {round(accessory_crit, 1)}%\n"
            f"아크패시브 치적: {arkpassive_crit}%\n"
            f"총 치적: {round(total, 1)}%"
        )

        await message.channel.send(msg)
        return True

    except Exception as e:
        await message.channel.send(f"❌ 치적 계산 중 오류 발생: {e}")
        return False

async def handle_armory(message, content):
    if not content.startswith("/"):
        return False

    char_name = content[1:].strip()
    if not char_name:
        return False

    headers = get_auth_headers()

    siblings_url = f"https://developer-lostark.game.onstove.com/characters/{char_name}/siblings"
    armory_list = []

    async with aiohttp.ClientSession() as session:
        async with session.get(siblings_url, headers=headers) as resp:
            if resp.status != 200:
                await message.channel.send("원정대 API 조회 실패")
                return True
            siblings_data = await resp.json()

        gem_prices_local = await get_gem_prices()

        for c in siblings_data:
            item_level = float(c["ItemAvgLevel"].replace(",", ""))
            if item_level < 1660:
                continue

            single_name = c["CharacterName"]
            encoded = quote(single_name)

            profile_url = f"https://developer-lostark.game.onstove.com/armories/characters/{encoded}/profiles"
            async with session.get(profile_url, headers=headers) as resp2:
                if resp2.status != 200:
                    continue
                profile_data = await resp2.json()
                char_class = profile_data.get("CharacterClassName", "Unknown")
                combat_power = profile_data.get("CombatPower", 0)

            gem_url = f"https://developer-lostark.game.onstove.com/armories/characters/{encoded}/gems"
            async with session.get(gem_url, headers=headers) as resp3:
                if resp3.status != 200:
                    gems = []
                else:
                    gem_data = await resp3.json()
                    gems_raw = gem_data.get("Gems")
                    if not isinstance(gems_raw, list):
                        gems_raw = []
                    gems = [
                        re.sub(r"<.*?>", "", g.get("Name", "")).strip().replace(" ", "")
                        for g in gems_raw if g.get("Name")
                    ]

            armory_list.append({
                "name": single_name,
                "class": char_class,
                "level": item_level,
                "combat_power": combat_power,
                "gems": gems
            })

    armory_list.sort(key=lambda x: x["level"], reverse=True)
    grand_total = 0
    msg = "```css\n"
    for c in armory_list:
        msg += f"[{c['class']}] {c['name']} ({c['level']}, 전투력 {c['combat_power']})\n"
        if c["gems"]:
            gem_counter = Counter()
            for g in c["gems"]:
                clean_name, is_bound = clean_gem_name(g)
                gem_counter[(clean_name, is_bound)] += 1

            total_price = 0
            for (gem_name, is_bound), count in gem_counter.items():
                display_name = f"{gem_name} (귀속)" if is_bound else gem_name
                msg += f"• {display_name} x{count}\n"

                if not is_bound:
                    price = 0
                    if gem_name in gem_prices_local:
                        price = gem_prices_local[gem_name]
                    elif "광휘" in gem_name:
                        level_match = re.search(r"\d+레벨", gem_name)
                        if level_match:
                            level = level_match.group()
                            price = gem_prices_local.get(f"{level} 겁화", 0)
                    total_price += price * count

                print(
                    f"DEBUG {gem_name}, bound: {is_bound} -> price considered: {0 if is_bound else price}, count: {count}"
                )

            msg += f"💰 보석 총 가격: {total_price:,} 골드\n"
            grand_total += total_price
        else:
            msg += "• 보석 없음\n"
        msg += "\n"
    msg += "\n====================\n"
    msg += f"🔥 원정대 총 보석 가격: {grand_total:,} 골드\n"
    msg += "```"

    await message.channel.send(msg)
    return True

def clean_gem_name(name: str):
    is_bound = "(귀속)" in name
    name_clean = name.replace("(귀속)", "").strip()
    match = re.search(r"(\d+레벨)\s*(겁화|작열|광휘)", name_clean)
    if match:
        return match.group(1) + " " + match.group(2), is_bound
    return name_clean, is_bound

async def get_gem_prices():
    url = "https://developer-lostark.game.onstove.com/auctions/items"
    headers = get_json_headers()

    gems = [
        "6레벨 겁화", "6레벨 작열",
        "7레벨 겁화", "7레벨 작열",
        "8레벨 겁화", "8레벨 작열",
        "9레벨 겁화", "9레벨 작열",
        "10레벨 겁화", "10레벨 작열"
    ]

    gem_prices_local = {}

    async with aiohttp.ClientSession() as session:
        for gem in gems:
            payload = {
                "ItemLevelMin": 0,
                "ItemLevelMax": 1800,
                "CategoryCode": 210000,
                "ItemTier": 4,
                "ItemName": gem,
                "PageNo": 1,
                "Sort": "BUY_PRICE",
                "SortCondition": "ASC"
            }

            async with session.post(url, headers=headers, json=payload) as resp:
                if resp.status != 200:
                    gem_prices_local[gem] = 0
                    continue

                data = await resp.json()
                items = data.get("Items", [])
                cheapest_price = None

                for item in items:
                    price = item["AuctionInfo"]["BuyPrice"]
                    if price and (cheapest_price is None or price < cheapest_price):
                        cheapest_price = price

                gem_prices_local[gem] = cheapest_price or 0

    print(gem_prices_local)
    return gem_prices_local

async def handle_gem(message, content):
    if content != "/보석":
        return False

    url = "https://developer-lostark.game.onstove.com/auctions/items"
    headers = get_json_headers()

    gems = [
        "6레벨 겁화", "6레벨 작열",
        "7레벨 겁화", "7레벨 작열",
        "8레벨 겁화", "8레벨 작열",
        "9레벨 겁화", "9레벨 작열",
        "10레벨 겁화", "10레벨 작열"
    ]

    result_msg = "💎 보석 시세 (최저가)\n\n"

    async with aiohttp.ClientSession() as session:
        for gem in gems:
            payload = {
                "ItemLevelMin": 0,
                "ItemLevelMax": 1800,
                "CategoryCode": 210000,
                "ItemTier": 4,
                "ItemName": gem,
                "PageNo": 1,
                "Sort": "BUY_PRICE",
                "SortCondition": "ASC"
            }

            async with session.post(url, headers=headers, json=payload) as resp:
                if resp.status != 200:
                    result_msg += f"{gem} : 조회 실패\n"
                    continue

                data = await resp.json()
                items = data.get("Items", [])

                cheapest_price = None

                for item in items:
                    price = item["AuctionInfo"]["BuyPrice"]
                    if price and (cheapest_price is None or price < cheapest_price):
                        cheapest_price = price

                if cheapest_price:
                    result_msg += f"{gem} : {cheapest_price:,} 골드\n"
                else:
                    result_msg += f"{gem} : 매물 없음\n"

    await message.channel.send(result_msg)
    return True

async def handle_engraving(message, content):
    if content != "/유각":
        return False

    url = "https://developer-lostark.game.onstove.com/markets/items"
    headers = get_json_headers()

    result_msg = "📜 유물 각인서 시세\n\n"

    async with aiohttp.ClientSession() as session:
        all_items = []

        for page in range(1, 3):
            payload = {
                "CategoryCode": 40000,
                "PageNo": page,
                "Sort": "CURRENT_MIN_PRICE",
                "SortCondition": "DESC"
            }

            async with session.post(url, headers=headers, json=payload) as resp:
                if resp.status != 200:
                    await message.channel.send("API 조회 실패")
                    return True

                data = await resp.json()
                items = data.get("Items", [])
                all_items.extend(items)

        for item in all_items:
            name = item["Name"].replace("유물 ", "").replace(" 각인서", "")
            price = item["CurrentMinPrice"]
            result_msg += f"{name} : {price:,}g\n"

    await message.channel.send(result_msg)
    return True

async def handle_auction(message, content):
    if not content.startswith("/"):
        return False

    parts = content[1:].split()

    if len(parts) != 2:
        return False

    try:
        price = int(parts[0])
        party = int(parts[1])
    except:
        return False

    if party not in [3, 4, 8]:
        return False

    if party == 3:
        split = int(price * 0.95 / 3)
        await message.channel.send(
            f"💰 3인 경매 계산\n"
            f"1인당 : {split:,} 골드"
        )
        return True

    if party == 4:
        direct_price = price * 0.75
    else:
        direct_price = price * 0.875

    direct_share = direct_price / (party - 1)

    break_even = price * 0.95 * (party - 1) / party
    break_even_share = break_even / (party - 1)
    break_even_profit = price * 0.95 - break_even

    bid = break_even / 1.1
    bid_share = bid / (party - 1)
    bid_profit = price * 0.95 - bid

    await message.channel.send(
        f"💰 {party}인 경매 계산\n\n"
        f"직접사용\n"
        f"입찰적정가 {int(direct_price):,}\n"
        f"분배금 {int(direct_share):,}\n\n"
        f"손익분기점\n"
        f"{int(break_even):,}\n"
        f"분배금 {int(break_even_share):,}\n"
        f"판매차익 {int(break_even_profit):,}\n\n"
        f"입찰적정가\n"
        f"{int(bid):,}\n"
        f"분배금 {int(bid_share):,}\n"
        f"판매차익 {int(bid_profit):,}"
    )

    return True

async def handle_raid(message, content):
    global count_4, count_last

    if not content.startswith("/"):
        return False

    parts = content.split()

    if len(parts) != 2:
        return False

    raid = parts[1]

    if raid not in ["4막", "종막"]:
        return False

    if raid == "4막":
        count_4 += 1
    elif raid == "종막":
        count_last += 1

    await message.channel.send(
        f"📊 진행 상황\n"
        f"4막 : {count_4}/{TARGET_4}\n"
        f"종막 : {count_last}/{TARGET_LAST}"
    )

    return True

async def handle_status(message, content):
    if content != "/현황":
        return False

    def progress_bar(current, total):
        filled = "🟩" * current
        empty = "⬜" * (total - current)
        return f"{filled}{empty} {current}/{total}"

    embed = discord.Embed(
        title="🛡️ 이번달 레이드 진행 현황",
        color=0x00ff00
    )
    embed.add_field(name="4막", value=progress_bar(count_4, TARGET_4), inline=True)
    embed.add_field(name="종막", value=progress_bar(count_last, TARGET_LAST), inline=True)

    await message.channel.send(embed=embed)
    return True

async def handle_reset(message, content):
    global count_4, count_last

    if content != "/초기화":
        return False

    count_4 = 0
    count_last = 0

    await message.channel.send("초기화 진행중...")

    async for msg in message.channel.history(limit=100):
        await msg.delete()

    await message.channel.send("✅ 모든 기록 초기화 완료")
    return True

async def handle_misc(message, content):
    if content == "/혜진":
        await message.channel.send("뱃살보송...")
        return True

    return False

# =========================
# 슬래시 명령어
# =========================
@bot.tree.command(name="도움", description="명령어 목록 보기")
async def help_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(
        "📖 명령어 목록\n"
        "/캐릭터이름 4막\n"
        "/캐릭터이름 종막\n"
        "/현황\n"
        "/초기화(현재 채널 메시지기록 초기화)"
    )

async def main():
    try:
        await start_http_server()
        await bot.start(TOKEN)
    except asyncio.CancelledError:
        await bot.close()
        raise
    finally:
        try:
            await bot.close()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("[shutdown] 사용자 종료 요청으로 봇을 종료합니다.")
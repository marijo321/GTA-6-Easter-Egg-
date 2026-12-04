# GTA VI Mysterie-AI 🕵️

*This is an AI that helps solve GTA 6 Easter Eggs.*

En AI-detektiv som samlar in olösta mysterier och Easter eggs från GTA VI (Reddit, GTAForums, webben och dina egna
anteckningar), kopplar ihop ledtrådarna, jämför med tidigare GTA/RDR-spel och verkliga Florida, och föreslår
**konkreta nästa steg** att testa i spelet.

## Hur det fungerar

```
Reddit / GTAForums / webbsidor / egna anteckningar
        │  python cli.py samla …   (körs på din dator)
        ▼
mysterier.db  (SQLite med fulltextsök, lokalt)
        ▲  search_clues / get_clue / save_theory
        │
Claude-agent (Managed Agents, claude-opus-5-5)
  + webbsök/webbhämtning + sandlåda (Python för chiffer m.m.)
```

- **Insamlarna** körs på din dator och sparar trådar (med kommentarer) i en lokal databas med fulltextsök.
- **Agenten** körs hos Anthropic (Managed Agents). Den söker i din databas via egna verktyg, söker på webben,
  kan avkoda chiffer/koordinater med Python, tittar på dina skärmdumpar och sparar teorier som finns kvar mellan sessioner.
- Varje svar skiljer på **Bekräftat / Rapporterat / Spekulation**, anger källor och slutar med **Nästa steg**.

## 💸 Gratisläge (inget API-konto, inga extra kostnader)

Insamlingen är alltid gratis. För själva analysen kan du använda det Claude-abonnemang du redan har:

**Alternativ A – claude.ai (enklast)**
```bash
pip install requests beautifulsoup4
python cli.py samla allt
python cli.py exportera --sok ufo fyr --fraga "Vad betyder ljusen vid fyren och vad ska jag testa?"
```
Ladda upp filen `ledtradar_till_claude.md` i en ny chatt på claude.ai. Slå på **webbsökning** i chatten
(knappen för verktyg/sökning under textrutan) så letar Claude även efter nytt material på nätet medan den svarar. Den innehåller instruktioner, dina
ledtrådar och tidigare teorier. Utan `--sok` tas de senaste 200 ledtrådarna med.

**Alternativ B – Claude Code**
Öppna den här mappen i Claude Code. `CLAUDE.md` gör Claude till detektiven: den söker i `mysterier.db`, söker på
webben och sparar teorier. Fråga till exempel: *"Vilka olösta mysterier finns i databasen och vad är nästa steg?"*

## 💳 API-läge (valfritt, kostar pengar)

Kräver ett konto på platform.claude.com med krediter (separat från claude.ai-abonnemanget). Då körs detektiven
som en Managed Agent med egna verktyg, kostnadstak per session och kommandona `fraga`, `chatt` och `rapport`.

### Kom igång (API-läge)

```bash
pip install -r requirements.txt
```

Inloggning mot Claude API (en gång):

```bash
ant auth login   # eller: export ANTHROPIC_API_KEY=...
```

Skapa agenten och miljön (en gång):

```bash
python cli.py setup
```

### Användning

```bash
python cli.py samla allt                                    # Reddit + GTAForums + hela webben + länkar
python cli.py samla webb                                    # sökmotorer (26 sökfraser, 9 språk) + GTA-wikis + länkföljning
python cli.py samla webb --sok "gta 6 lighthouse morse" --djup 2
python cli.py samla lankar                                  # följ länkar som nämns i insamlade inlägg
python cli.py samla reddit                                  # standard-subreddits + sökord
python cli.py samla reddit --sub GTA6 --sok "ufo" "cipher" --period month
python cli.py samla gtaforums --trad https://gtaforums.com/topic/<tråd>/ --sidor 10
python cli.py samla gtaforums --forum https://gtaforums.com/forum/<sektion>/
python cli.py samla url https://exempel.se/artikel
python cli.py lagg-till "Ljus vid fyren" "Kl 03 i åskväder blinkar fyren i ett mönster..."

python cli.py fraga "Vad vet vi om ljusen över Everglades och vad ska jag testa härnäst?"
python cli.py fraga "Vad betyder symbolerna?" --bild skarmdump1.png skarmdump2.jpg
python cli.py chatt                     # interaktiv chatt; fortsätt senare med --session <id>
python cli.py rapport                   # samlad rapport -> mysterierapport.md
python cli.py rapport --fokus "UFO:n"
python cli.py teorier                   # sparade teorier och nästa steg
python cli.py status
```

## Bra att veta

- **Kostnad:** varje session har ett kostnadstak (`--budget`, standard 3 USD för fråga/chatt och 8 USD för rapport).
  Managed Agents debiterar tokens + webbsökningar + sessionstid. Följ varje session live via länken som skrivs ut.
- **Nätverk:** agentens webbsökning är som standard begränsad till listan `ALLOWED_HOSTS` i `agent_config.py`
  (Reddit, GTAForums, Rockstar, Fandom-wikis, Wikipedia, YouTube, spelsajter m.fl.). Lägg till sajter där och kör
  `python cli.py setup --uppdatera --ny-miljo`. Vill du att den ska få söka **överallt**:
  `python cli.py setup --ny-miljo --obegransat`, men då får även sandlådan full internetåtkomst.
- **Godkännanden:** agenten kör verktyg i läget `auto`; anrop som servern är osäker på pausar och frågar dig `[j/N]`.
- **Reddit:** fungerar utan nyckel men med hård rate-limit. Skapa en gratis "script"-app på
  reddit.com/prefs/apps och sätt `REDDIT_CLIENT_ID` och `REDDIT_CLIENT_SECRET` för stabilare insamling.
- **Data:** sessionshistorik sparas hos Anthropic tills du raderar den. Din ledtrådsdatabas ligger lokalt i `mysterier.db`.
- **Ändra agenten:** redigera `agent_config.py` (systemprompt, verktyg, effort) och kör `python cli.py setup --uppdatera`
  – det skapar en ny version i stället för en ny agent.
- **Webbinsamlingen** söker via DuckDuckGo (med Bing som reserv) och GTA Wiki, besöker träffarna och följer länkar
  vidare. Bara sidor som nämner GTA VI *och* mysterieord sparas. Den följer robots.txt och hoppar över sajter som kräver
  inloggning (Discord, TikTok, Instagram, Facebook, X). Sökmotorer kan tillfälligt blockera för många sökningar –
  vänta då en stund och kör igen.
- Respektera sajternas villkor; insamlarna pausar mellan anropen och hämtar bara publika sidor.

## Filer

| Fil | Innehåll |
|---|---|
| `cli.py` | Kommandon, sessionshantering, egna verktyg |
| `agent_config.py` | Systemprompt, verktyg, modell, nätverkslista |
| `collectors.py` | Reddit-, GTAForums- och webbinsamlare |
| `kb.py` | SQLite-kunskapsbas med fulltextsök och teorier |
| `CLAUDE.md` | Instruktioner som gör Claude Code till detektiven (gratisläget) |

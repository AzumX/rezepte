"""Schätzt Nährwerte pro Portion aus der Zutatenliste.

Werte pro 100 g (Richtwerte, gerundet, nach üblichen Nährwerttabellen):
kcal, Eiweiß, Kohlenhydrate, davon Zucker, Fett, Ballaststoffe.
Zusatzangaben: stk = g pro Stück, el = g pro Esslöffel, ml = g pro ml (Dichte),
pck = g pro Päckchen/Packung, dose = g pro Dose/Glas/Becher, bund = g pro Bund.

Die Reihenfolge zählt: der erste passende Eintrag gewinnt, darum stehen spezielle
Begriffe (z. B. "kokosmilch") vor allgemeinen ("milch").
Ein Rezept kann im Frontmatter eigene Werte setzen (naehrwerte: {kcal: …, eiweiss: …}),
die haben Vorrang vor der Schätzung.
"""
from __future__ import annotations

import re

FELDER = ["kcal", "eiweiss", "kohlenhydrate", "zucker", "fett", "ballaststoffe"]

# (Muster, (kcal, eiweiß, KH, Zucker, Fett, Ballaststoffe), Zusatz)
T = [
    # ------- ohne Nährwert / vernachlässigbar
    (r"^wasser|wasser$|sprudel|mineralwasser|eiswürfel|heißes wasser|kaltes wasser", (0, 0, 0, 0, 0, 0), {}),
    (r"\bsalz\b|meersalz|kräutersalz|kristallsalz|pfeffer|muskat|zimt(?!zucker)|paprikapulver|curry(?!paste)|kreuzkümmel|kurkuma|oregano|thymian|majoran|rosmarin|lorbeer|nelke|sternanis|kümmel|fenchelsamen|chiliflocken|cayenne|garam masala|gewürz|vanilleschote|vanille(?!zucker|pudding)|natron|bohnenkraut|kardamom|piment|ingwerpulver|knoblauchpulver|zwiebelpulver|chilipulver|safran|ras el hanout|harissa|sambal|kapern|matcha|lavendel|kerbel|akazienfaser|dill|schnittlauch|petersilie(?!nwurzel)|basilikum|koriander|minze|kräuter(?!salz|frischkäse|quark|butter|crème|creme)|kresse|zitronengras|liebstöckel|salbei|estragon|chilischote|chili\b|peperoni(?!.*salami)", (0, 0, 0, 0, 0, 0), {}),
    (r"backpulver|weinstein", (100, 0, 25, 0, 0, 0), {"pck": 15, "el": 10}),
    (r"johannisbrotkernmehl|guarkernmehl|agar", (200, 5, 10, 0, 0, 80), {"el": 5}),
    (r"süßstoff|stevia|erythrit|xylit|xucker|süße nach|süßungsmittel", (0, 0, 0, 0, 0, 0), {"el": 12}),
    (r"essig|balsamico(?!-creme|creme)", (20, 0, 3, 3, 0, 0), {"el": 15, "ml": 1}),
    (r"balsamico-?creme", (250, 0, 60, 55, 0, 0), {"el": 20}),
    (r"senf", (90, 6, 6, 4, 5, 2), {"el": 15, "tl": 5}),
    (r"sojaso[ßs]e|austernsauce|pad-thai|sojasauce|tamari|worcester|maggi|fischsauce|fischsoße", (60, 8, 6, 2, 0, 0), {"el": 15, "ml": 1.1}),
    (r"ketchup", (110, 1, 25, 23, 0, 0), {"el": 15}),
    (r"brühe|fond|bouillon", (5, 0.5, 0.5, 0.3, 0.2, 0), {"ml": 1, "el": 5, "wuerfel": 10}),
    (r"hefeflocken", (350, 45, 35, 1, 5, 20), {"el": 5}),
    (r"frische hefe|hefe", (100, 12, 10, 0, 1, 7), {"wuerfel": 42, "pck": 7}),
    # ------- Fette und Öle
    (r"kokosmilch|kokosnussmilch", (190, 2, 3, 2, 19, 0), {"ml": 1, "dose": 400}),
    (r"erdnussbutter|erdnussmus|mandelmus|nussmus|cashewmus|tahin", (620, 25, 12, 5, 52, 8), {"el": 16}),
    (r"butterschmalz|ghee", (895, 0, 0, 0, 99, 0), {"el": 12}),
    (r"kräuterbutter", (650, 1, 2, 1, 70, 0), {"el": 12}),
    (r"butter(?!milch)|margarine", (740, 0.7, 0.6, 0.6, 82, 0), {"el": 12, "tl": 4}),
    (r"kokosöl|kokosfett", (880, 0, 0, 0, 99, 0), {"el": 12, "tl": 4, "ml": 0.92}),
    (r"öl\b|öl |öl$|olivenöl|rapsöl|sonnenblumenöl|sesamöl|erdnussöl|pflanzenöl|speiseöl|bratöl|fett zum", (884, 0, 0, 0, 100, 0), {"el": 12, "tl": 4, "ml": 0.92}),
    (r"mayonnaise|mayo", (680, 1, 3, 2, 75, 0), {"el": 15}),
    # ------- Milchprodukte
    (r"hafermilch|haferdrink", (45, 0.5, 7, 4, 1.5, 0.8), {"ml": 1}),
    (r"mandelmilch|mandeldrink|reismilch|pflanzendrink|sojamilch|sojadrink", (30, 1, 3, 2, 1.2, 0.3), {"ml": 1}),
    (r"kondensmilch", (130, 7, 10, 10, 7.5, 0), {"ml": 1}),
    (r"buttermilch", (37, 3.5, 4, 4, 0.5, 0), {"ml": 1}),
    (r"milchreis", (350, 7, 78, 0, 1, 1.5), {}),
    (r"halbfettmilch|fettarme milch|milch 1,5", (47, 3.4, 4.8, 4.8, 1.5, 0), {"ml": 1.03}),
    (r"milch", (64, 3.3, 4.8, 4.8, 3.5, 0), {"ml": 1.03}),
    (r"schlagsahne|sahne(?!quark|joghurt)|cremefine|kochsahne", (300, 2.4, 3.2, 3.2, 31, 0), {"ml": 1, "becher": 200, "el": 15}),
    (r"crème légère|crème fraîche|creme fraiche|crème fraiche|creme fraîche", (290, 2.5, 3, 3, 30, 0), {"becher": 150, "el": 15}),
    (r"schmand|saure sahne|sauerrahm", (200, 3, 4, 4, 20, 0), {"becher": 200, "el": 15}),
    (r"skyr", (63, 11, 4, 4, 0.2, 0), {"becher": 450, "el": 20}),
    (r"magerquark", (68, 12, 4, 4, 0.3, 0), {"becher": 250, "el": 20}),
    (r"quark", (110, 11, 3.5, 3.5, 5, 0), {"becher": 250, "el": 20}),
    (r"griechischer joghurt|griech", (120, 5, 4, 4, 10, 0), {"becher": 150, "el": 20}),
    (r"joghurt|kefir", (65, 4, 4.5, 4.5, 3.5, 0), {"becher": 150, "el": 20, "ml": 1}),
    (r"hüttenkäse|körniger frischkäse", (100, 12, 3, 3, 4.5, 0), {"becher": 200, "el": 20}),
    (r"frischkäse|doppelrahm|ziegenfrischkäse", (250, 6, 3.5, 3.5, 24, 0), {"becher": 175, "el": 20, "pck": 175}),
    (r"mozzarella light", (160, 20, 1, 1, 8.5, 0), {"stk": 125}),
    (r"burrata", (250, 12, 1, 1, 22, 0), {"stk": 125}),
    (r"mozzarella", (250, 18, 1, 1, 19, 0), {"stk": 125, "pck": 125}),
    (r"feta|schafskäse|hirtenkäse", (260, 17, 0.5, 0.5, 21, 0), {"pck": 200, "stk": 200}),
    (r"parmesan|pecorino|grana", (400, 33, 0, 0, 29, 0), {"el": 6}),
    (r"camembert|brie", (300, 20, 0, 0, 24, 0), {"stk": 125}),
    (r"halloumi", (320, 22, 2, 2, 25, 0), {"stk": 225, "pck": 225}),
    (r"gorgonzola|blauschimmel", (350, 19, 0, 0, 30, 0), {}),
    (r"ricotta", (150, 9, 3, 3, 11, 0), {"becher": 250}),
    (r"mascarpone", (450, 4.5, 3.5, 3.5, 47, 0), {"becher": 250}),
    (r"käse|greyerzer|gruyère|gouda|emmentaler|bergkäse|cheddar|edamer|reibekäse|raclette|hochland", (360, 25, 0, 0, 28, 0), {"scheibe": 20, "el": 7}),
    (r"eigelb|eidotter", (340, 16, 0.3, 0.3, 30, 0), {"stk": 18}),
    (r"eiweiß(?!pulver)|eiklar", (50, 11, 0.7, 0.7, 0.2, 0), {"stk": 35}),
    (r"proteinpulver|eiweißpulver|whey", (380, 75, 8, 4, 5, 0), {"el": 10}),
    (r"\bei(er|ern)?\b", (140, 12.5, 0.7, 0.7, 9.5, 0), {"stk": 55}),
    # ------- Fleisch und Fisch
    (r"speck|bacon|pancetta|guanciale|bauchspeck", (400, 14, 0, 0, 38, 0), {"scheibe": 10}),
    (r"salami|chorizo|peperoni-salami", (400, 22, 1, 1, 34, 0), {"scheibe": 5}),
    (r"schinken|kochschinken", (120, 19, 1, 1, 4.5, 0), {"scheibe": 15}),
    (r"würstchen|wiener|lyoner|cervelat|knackw|kasseler|bratwurst|bratwürste|wurst|blutwurst|leberkäse", (290, 13, 1, 1, 26, 0), {"stk": 80}),
    (r"maultasche", (210, 9, 25, 2, 8, 2), {"stk": 50}),
    (r"putenhack|hähnchenhack", (150, 20, 0, 0, 8, 0), {}),
    (r"rinderhack", (210, 20, 0, 0, 14, 0), {}),
    (r"hackfleisch|^hack|gehacktes\b", (250, 19, 0, 0, 19, 0), {}),
    (r"hähnchen|hühnchen|huhn|geflügel|pute|truthahn|chicken", (120, 23, 0, 0, 2.5, 0), {"stk": 150}),
    (r"rind|steak|gulasch|kalb", (150, 21, 0, 0, 7, 0), {"stk": 200}),
    (r"schwein|kotelett|schnitzel|filet(?!.*lachs)|lamm|fleisch", (170, 20, 0, 0, 10, 0), {"stk": 150}),
    (r"lachs", (200, 20, 0, 0, 13, 0), {"stk": 125}),
    (r"thunfisch", (110, 25, 0, 0, 1, 0), {"dose": 150}),
    (r"garnele|shrimp|scampi|krabben", (90, 19, 0, 0, 1.5, 0), {}),
    (r"fisch|kabeljau|seelachs|forelle|dorade|zander", (90, 19, 0, 0, 1.5, 0), {"stk": 125}),
    # ------- Getreide, Teigwaren, Backzutaten
    (r"puddingpulver|vanillepudding", (350, 0.5, 86, 0, 0, 0), {"pck": 37, "el": 10}),
    (r"speisestärke|maisstärke|kartoffelstärke|tapioka|saucenbinder|soßenbinder", (350, 0.5, 86, 0, 0, 0), {"el": 10, "tl": 3}),
    (r"kakao", (360, 20, 11, 1, 22, 30), {"el": 6}),
    (r"kuvertüre|glasur|schokobons|schokodrops|schokolade|schokostreusel|nutella|nuss-nougat", (530, 7, 50, 45, 33, 7), {"el": 15, "tafel": 100}),
    (r"puderzucker|tortenguss|götterspeise|zucker|kandis|rohrzucker", (400, 0, 100, 100, 0, 0), {"el": 15, "tl": 5, "pck": 8}),
    (r"honig|grenadine|agavendicksaft|ahornsirup|sirup|dattelsirup|reissirup", (310, 0.3, 78, 75, 0, 0), {"el": 20, "tl": 7, "ml": 1.35}),
    (r"marmelade|konfitüre|fruchtaufstrich", (250, 0.4, 60, 58, 0, 1), {"el": 20}),
    (r"mandelmehl|gemahlene mandeln|mandeln gemahlen", (580, 22, 6, 4, 50, 10), {"el": 8}),
    (r"gemahlene haselnüsse|haselnüsse gemahlen", (640, 14, 10, 4, 61, 8), {"el": 8}),
    (r"kokosmehl", (380, 18, 20, 10, 12, 40), {"el": 8}),
    (r"haferflocken|schmelzflocken|hafermehl|haferkleie|porridge", (370, 13.5, 58, 1, 7, 10), {"el": 8}),
    (r"vollkornmehl|dinkelvollkorn", (330, 13, 60, 1, 2.5, 10), {"el": 10}),
    (r"mehl(?!ig)|semmelbrösel|paniermehl|grieß|griess", (345, 11, 71, 1, 1.5, 4), {"el": 10, "tl": 3}),
    (r"blätterteig", (390, 6, 35, 2, 25, 1.5), {"pck": 275, "stk": 275}),
    (r"pizzateig|hefeteig|quiche-teig|mürbeteig|strudelteig|yufka|filoteig", (280, 7, 45, 3, 8, 2), {"pck": 400}),
    (r"wrap|tortilla", (300, 8, 50, 3, 7, 3), {"stk": 60}),
    (r"toast|brötchen|baguette|ciabatta|brot|naan|fladenbrot|pita|semmel", (250, 8.5, 48, 3, 2, 4), {"scheibe": 30, "stk": 60}),
    (r"gnocchi", (150, 4, 32, 1, 0.5, 2), {"pck": 400}),
    (r"spätzle", (160, 5, 30, 1, 2, 2), {"pck": 400}),
    (r"linsennudeln|kichererbsennudeln|proteinnudeln", (340, 25, 50, 2, 2, 10), {}),
    (r"reisnudeln|glasnudeln|woknudeln|mie", (360, 6, 80, 0, 1, 2), {"pck": 250}),
    (r"nudel|pasta|spaghetti|penne|tagliatelle|linguine|fusilli|farfalle|makkaroni|lasagne|orzo|rigatoni|tortiglioni|cannelloni|tortellini|ravioli|bandnudel", (355, 12, 70, 3, 1.5, 3.5), {"stk": 10}),
    (r"milchreis", (350, 7, 78, 0, 1, 1.5), {}),
    (r"reis|basmati|jasmin|risotto|arborio", (350, 7, 78, 0, 0.6, 1.4), {"tasse": 185}),
    (r"bulgur|couscous|quinoa|hirse|buchweizen|zartweizen|ebly|polenta|maisgrieß", (350, 12, 70, 1, 2, 7), {"tasse": 175}),
    (r"chia", (490, 17, 8, 0, 31, 34), {"el": 12}),
    (r"leinsamen|flohsamen", (500, 20, 2, 1, 40, 30), {"el": 10}),
    (r"sesam|saaten|mohn|amaranth|sonnenblumenkern|kürbiskern|kerne|samen", (580, 24, 10, 2, 48, 9), {"el": 9}),
    (r"pinienkern", (680, 14, 4, 4, 68, 4), {"el": 10}),
    (r"erdnüsse|erdnuss", (590, 25, 8, 4, 49, 11), {"el": 10, "handvoll": 30}),
    (r"mandel|walnuss|haselnuss|cashew|nüsse|nuss|pistazie|pekan|macadamia", (630, 18, 8, 4, 56, 8), {"el": 9, "handvoll": 30}),
    (r"kokosraspel|kokosflocken|kokoschips", (650, 6, 6, 6, 63, 20), {"el": 6}),
    (r"rosinen|datteln|cranberries getrocknet|getrocknete aprikosen|trockenfrüchte|feigen getrocknet", (300, 2.5, 68, 65, 0.5, 6), {"stk": 8, "el": 15}),
    # ------- Hülsenfrüchte, Tofu
    (r"grüne bohnen|brechbohnen|buschbohnen|stangenbohnen", (30, 2, 5, 2, 0.2, 2), {}),
    (r"rote linsen|linsen", (330, 24, 50, 2, 1.5, 11), {"tasse": 190}),
    (r"kichererbsen", (120, 7, 16, 1, 2.5, 6), {"dose": 240}),
    (r"kidneybohnen|weiße bohnen|schwarze bohnen|bohnen(?!.*grün)|cannellini|borlotti", (100, 7, 14, 1, 0.5, 6), {"dose": 250}),
    (r"edamame|sojabohnen", (120, 11, 7, 2, 5, 5), {}),
    (r"tofu|tempeh", (130, 13, 2, 1, 8, 1), {"pck": 200, "stk": 200}),
    # ------- Gemüse
    (r"süßkartoffel", (85, 1.6, 18, 4, 0.1, 3), {"stk": 300}),
    (r"kartoffel|drillinge", (75, 2, 15, 0.8, 0.1, 2), {"stk": 120}),
    (r"pommes", (150, 2.5, 25, 0.5, 5, 2.5), {}),
    (r"getrocknete tomaten", (250, 5, 20, 15, 16, 7), {"stk": 8, "el": 15}),
    (r"tomatenmark", (90, 4.5, 14, 12, 0.5, 3), {"el": 15, "tl": 5, "tube": 200, "dose": 70}),
    (r"passierte tomaten|tomatenpassata|stückige tomaten|gehackte tomaten|tomaten aus der dose|pizzatomaten|dosentomaten|geschälte tomaten", (25, 1.3, 4, 3.5, 0.2, 1), {"dose": 400, "pck": 500, "ml": 1}),
    (r"tomate|kirschtomate|cocktailtomate|cherrytomate", (18, 1, 3, 2.6, 0.2, 1.2), {"stk": 100}),
    (r"ajvar|pesto", (300, 4, 8, 5, 28, 2), {"el": 15, "glas": 190}),
    (r"oliven", (150, 1, 1, 0, 15, 3), {"stk": 4}),
    (r"frühlingszwiebel|lauchzwiebel", (30, 2, 5, 3, 0.3, 2), {"stk": 20, "bund": 120}),
    (r"zwiebel|schalotte", (40, 1.2, 8, 5, 0.2, 1.5), {"stk": 80}),
    (r"knoblauch|knoblauchzehe", (140, 6, 28, 1, 0.1, 2), {"stk": 4, "zehe": 4}),
    (r"ingwer", (70, 2, 15, 2, 0.6, 2), {"stk": 15}),
    (r"möhre|karotte|möhren", (36, 1, 7, 5, 0.2, 3), {"stk": 80}),
    (r"zucchini", (17, 1.2, 2.5, 2, 0.3, 1), {"stk": 250}),
    (r"aubergine", (24, 1, 4, 3, 0.2, 3), {"stk": 300}),
    (r"spitzpaprika|paprika|paprikaschote", (30, 1, 5, 4.5, 0.3, 2), {"stk": 160}),
    (r"brokkoli|broccoli", (34, 3.5, 3, 2, 0.4, 3), {"stk": 400, "kopf": 400}),
    (r"blumenkohl", (25, 2.5, 2.5, 2.5, 0.3, 3), {"stk": 700, "kopf": 700}),
    (r"pastinake|petersilienwurzel|steckrübe|kohlrabi|rettich|radieschen", (40, 1.5, 7, 4, 0.3, 3), {"stk": 150}),
    (r"rosenkohl|grünkohl|wirsing|weißkohl|rotkohl|spitzkohl|kohl|chinakohl|pak choi", (35, 3, 5, 4, 0.3, 4), {"stk": 800, "kopf": 800}),
    (r"gurke", (14, 0.6, 2, 2, 0.1, 0.5), {"stk": 400}),
    (r"spinat|mangold|rucola|feldsalat|salat|eisberg|kopfsalat|romana|radicchio|endivie|babyleaf|blattsalat|brunnenkresse|chicor", (20, 2, 2, 1, 0.3, 2), {"stk": 300, "kopf": 300, "handvoll": 30, "bund": 100}),
    (r"steinpilze getrocknet|getrocknete steinpilze", (300, 25, 30, 5, 3, 20), {}),
    (r"champignon|pilz|seitlinge|egerlinge|pfifferling|shiitake", (22, 3, 1, 0.5, 0.3, 2), {"stk": 20}),
    (r"lauch|porree", (30, 2, 4, 3, 0.3, 2.5), {"stk": 200, "stange": 200}),
    (r"sellerie|staudensellerie|knollensellerie", (20, 1.5, 2.5, 2, 0.2, 3), {"stk": 50, "stange": 50}),
    (r"fenchel", (30, 1.4, 3, 3, 0.3, 3), {"stk": 250}),
    (r"kürbis|hokkaido", (40, 1.5, 8, 4, 0.2, 2.5), {"stk": 1000}),
    (r"rote bete|rote beete", (45, 1.5, 8, 7, 0.1, 2.5), {"stk": 150}),
    (r"spargel", (20, 2, 2, 2, 0.1, 1.5), {"stk": 20}),
    (r"erbsen", (80, 5, 12, 5, 0.4, 5), {"dose": 280}),
    (r"mais", (90, 3, 16, 4, 1.2, 2.5), {"dose": 285}),
    (r"sojasprossen|sprossen", (30, 3, 3, 2, 0.5, 2), {}),
    (r"currypaste", (150, 3, 12, 6, 10, 4), {"el": 15}),
    (r"hummus", (300, 8, 14, 1, 24, 6), {"el": 20}),
    (r"cornichon|gewürzgurke|essiggurke", (20, 1, 3, 2, 0.2, 1), {"glas": 360}),
    (r"salsa", (35, 1.5, 7, 5, 0.2, 1.5), {"ml": 1}),
    (r"tk-gemüse|gemüse nach wahl|gemüsemischung|gemüse", (40, 2, 6, 3, 0.3, 3), {}),
    (r"avocado", (200, 2, 2, 0.5, 20, 7), {"stk": 150}),
    # ------- Obst
    (r"zitronensaft|limettensaft", (25, 0.4, 7, 2.5, 0.2, 0), {"el": 15, "tl": 5, "ml": 1}),
    (r"orangensaft|apfelsaft|traubensaft|ananassaft|saft", (45, 0.6, 10, 9, 0.2, 0.2), {"ml": 1}),
    (r"zitrone|limette", (35, 0.7, 3, 2.5, 0.6, 1), {"stk": 40}),
    (r"apfelmus|apfelmark|obstgläschen", (75, 0.3, 17, 15, 0.2, 1.5), {"glas": 360, "el": 20}),
    (r"banane", (95, 1.1, 21, 17, 0.2, 2), {"stk": 120}),
    (r"apfel|äpfel", (55, 0.3, 12, 10, 0.2, 2.3), {"stk": 150}),
    (r"birne", (55, 0.5, 12, 10, 0.3, 3), {"stk": 160}),
    (r"orange|mandarine|clementine|orangenscheibe", (45, 1, 9, 8, 0.2, 2), {"stk": 150}),
    (r"mango", (60, 0.6, 13, 13, 0.4, 1.7), {"stk": 300}),
    (r"ananas", (55, 0.5, 12, 12, 0.1, 1.2), {"stk": 900}),
    (r"wassermelone|melone", (35, 0.6, 8, 8, 0.2, 0.4), {"stk": 1000}),
    (r"granatapfel|granatäpfel", (80, 1.5, 17, 14, 1, 4), {"stk": 150}),
    (r"kiwi", (60, 1, 11, 9, 0.5, 3), {"stk": 75}),
    (r"pfirsich|nektarine|aprikose|pflaume|zwetschge", (45, 0.8, 10, 9, 0.1, 1.8), {"stk": 120}),
    (r"weintrauben|trauben", (70, 0.7, 16, 16, 0.3, 1), {}),
    (r"schattenmorellen|kirschen", (55, 1, 12, 11, 0.3, 1.5), {"glas": 350}),
    (r"beeren|erdbeer|himbeer|blaubeer|heidelbeer|brombeer|johannisbeer|tk-früchte|früchte|obst", (40, 1, 7, 6, 0.4, 4), {"handvoll": 60, "stk": 12}),
    (r"cola(?! zero| light)|limonade", (42, 0, 10.6, 10.6, 0, 0), {"ml": 1}),
    (r"wein|sekt|prosecco|bier|rum|likör|licor|batida|kirschwasser|amaretto", (80, 0, 3, 1, 0, 0), {"ml": 1}),
    (r"kaffee|espresso|\btee\b", (2, 0, 0, 0, 0, 0), {"ml": 1}),
]

MUSTER = [(re.compile(m, re.I), werte, extra) for m, werte, extra in T]

# Mengen in Gramm je Einheit, wenn die Zutat keine eigene Angabe hat
STANDARD = {"el": 15, "tl": 5, "msp": 0.5, "prise": 0.5, "handvoll": 30, "bund": 30, "dose": 400,
            "pck": 200, "becher": 200, "glas": 350, "scheibe": 25, "stange": 100, "zweig": 1,
            "stiel": 1, "blatt": 1, "tropfen": 0, "schuss": 10, "spritzer": 3, "kopf": 400,
            "tasse": 150, "wuerfel": 10, "tafel": 100, "zehe": 4, "tube": 200, "stk": 100}

EINHEIT_KEY = {
    "g": ("g", 1), "gramm": ("g", 1), "kg": ("g", 1000), "kilo": ("g", 1000), "mg": ("g", 0.001),
    "ml": ("ml", 1), "l": ("ml", 1000), "liter": ("ml", 1000), "cl": ("ml", 10), "dl": ("ml", 100),
    "el": ("el", 1), "tl": ("tl", 1), "msp.": ("msp", 1), "msp": ("msp", 1), "prise": ("prise", 1),
    "prisen": ("prise", 1), "tasse": ("tasse", 1), "tassen": ("tasse", 1), "becher": ("becher", 1),
    "dose": ("dose", 1), "dosen": ("dose", 1), "pck.": ("pck", 1), "pck": ("pck", 1),
    "päckchen": ("pck", 1), "packung": ("pck", 1), "packungen": ("pck", 1), "bund": ("bund", 1),
    "zehe": ("zehe", 1), "zehen": ("zehe", 1), "scheibe": ("scheibe", 1), "scheiben": ("scheibe", 1),
    "stück": ("stk", 1), "stk.": ("stk", 1), "stk": ("stk", 1), "st.": ("stk", 1),
    "handvoll": ("handvoll", 1), "glas": ("glas", 1), "gläser": ("glas", 1), "würfel": ("wuerfel", 1),
    "zweig": ("zweig", 1), "zweige": ("zweig", 1), "stange": ("stange", 1), "stangen": ("stange", 1),
    "stängel": ("stiel", 1), "stiel": ("stiel", 1), "stiele": ("stiel", 1), "blatt": ("blatt", 1),
    "blätter": ("blatt", 1), "tropfen": ("tropfen", 1), "schuss": ("schuss", 1),
    "spritzer": ("spritzer", 1), "knolle": ("stk", 1), "knollen": ("stk", 1), "kopf": ("kopf", 1),
    "köpfe": ("kopf", 1), "tafel": ("tafel", 1), "tafeln": ("tafel", 1), "beutel": ("pck", 1),
    "tüte": ("pck", 1), "cm": ("cm", 1),
}

GROESSE = [(r"\b(sehr )?(groß|große|großer|großes|großen)\b", 1.3), (r"\b(klein|kleine|kleiner|kleines|kleinen)\b", 0.7)]


def finde(name: str):
    """Sucht zuerst im Hauptnamen (ohne Klammern/Alternativen), dann im ganzen Text."""
    voll = name.lower()
    kern = re.split(r"\(| oder |,", voll)[0]
    for n in (kern, voll):
        for rx, werte, extra in MUSTER:
            if rx.search(n):
                return werte, extra
    return None, None


NEBENBEI = re.compile(r"zum (an)?braten|zum garnieren|zum servieren|zum bestreuen|für die form|"
                      r"nach (geschmack|belieben|bedarf)|optional|evtl|etwas|zum einfetten|zum frittieren", re.I)


def gramm(z: dict, extra: dict) -> float | None:
    """Menge einer Zutat in Gramm (None = unbekannt)."""
    menge = z.get("menge")
    if menge is None:
        return None
    if z.get("bis") is not None:
        menge = (menge + z["bis"]) / 2
    einheit = (z.get("einheit") or "").lower()
    art, faktor = EINHEIT_KEY.get(einheit, ("stk", 1)) if einheit else ("stk", 1)
    if art == "g":
        return menge * faktor
    if art == "ml":
        return menge * faktor * extra.get("ml", 1)
    if art == "cm":  # z. B. Ingwer
        return menge * 5
    if art == "tl":
        g = extra.get("tl") or (extra["el"] / 3 if "el" in extra else STANDARD["tl"])
        return menge * g
    if art == "stk":
        g = extra.get("stk")
        if g is None:
            g = STANDARD["stk"]
        name = z.get("name", "").lower()
        for rx, f in GROESSE:
            if re.search(rx, name):
                g *= f
                break
        return menge * g
    g = extra.get(art)
    if g is None and art in ("becher", "glas"):
        g = extra.get("dose")
    if g is None:
        g = STANDARD.get(art, 0)
    return menge * g


def berechne(rezept: dict) -> dict | None:
    """Nährwerte pro Portion + Abdeckung. None, wenn zu wenig erkannt wurde."""
    summe = dict.fromkeys(FELDER, 0.0)
    gewicht = 0.0
    erkannt = unbekannt = 0
    fehlend = []
    ohne_menge = []
    for z in rezept.get("zutaten", []):
        werte, extra = finde(z.get("name", ""))
        g = gramm(z, extra or {})
        if werte is None:
            if g is not None and g > 0:
                unbekannt += 1
                fehlend.append(z.get("text") or z.get("name"))
            continue
        if g is None:
            if werte[0] >= 100 and not NEBENBEI.search(z.get("text") or ""):
                ohne_menge.append(z.get("text") or z.get("name"))
            continue
        if not any(werte) and not extra and (z.get("einheit") or "stk").lower() in ("stk", "stück", "prise", "msp."):
            g = 0
        erkannt += 1
        gewicht += g
        for f, w in zip(FELDER, werte):
            summe[f] += w * g / 100
    if erkannt == 0 or summe["kcal"] <= 0:
        return None
    portionen = rezept.get("portionen") or 1
    pro = {f: round(v / portionen, 1) for f, v in summe.items()}
    pro["kcal"] = round(pro["kcal"])
    return {
        "pro_portion": pro,
        "portion_g": round(gewicht / portionen),
        "pro_100g": {f: round(v * 100 / gewicht, 1) for f, v in summe.items()} if gewicht else None,
        "abdeckung": round(erkannt / (erkannt + unbekannt), 2),
        "fehlend": fehlend,
        "ohne_menge": ohne_menge,
        "quelle": "geschätzt",
    }


def naehrwerte(rezept: dict) -> dict | None:
    manuell = rezept.get("naehrwerte")
    berechnet = berechne(rezept)
    if isinstance(manuell, dict) and manuell.get("kcal"):
        pro = {f: manuell.get(f) for f in FELDER if manuell.get(f) is not None}
        return {"pro_portion": pro, "portion_g": manuell.get("portion_g") or (berechnet or {}).get("portion_g"),
                "pro_100g": None, "abdeckung": 1, "fehlend": [], "ohne_menge": [], "quelle": manuell.get("quelle", "laut Rezept")}
    return berechnet

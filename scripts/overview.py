# -*- coding: utf-8 -*-
"""ОБЩАЯ СВОДКА: регион в цифрах и структура экономики.

Числа берутся из выборки сборника (data/rosstat/saratov_tables.json) через
rosstat_values — в коде нет ни одной вписанной вручную цифры.
"""
import csv, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "steps"))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import rosstat_values as rv
import paths
from metrics import municipal_metrics, shown
from source_data import read_csv

P = paths.get()
OUT = P.analiz
os.makedirs(OUT, exist_ok=True)
t = rv.load(P.tables)

# ---------------------------------------------------------------- показатели
area = rv.require(t, "1.1", label="Площадь территории", part=0)
pop = rv.require(t, "1.1", label="Численность   населения", part=0)
employed = rv.require(t, "1.1", label="численность занятых", part=0)
income = rv.require(t, "1.1", label="денежные доходы", part=0)
wage = rv.require(t, "1.1", label="заработная плата", part=0)
grp = rv.require(t, "1.1", label="Валовой  региональ", part=0)
grp_pc = rv.require(t, "9.2", year=2023)        # опубликованное значение, не расчёт
invest = rv.require(t, "1.1", label="Инвестиции  в основной", part=0)
pop_2010 = rv.require(t, "2.1", year=2010)
urban = rv.require(t, "2.3", year=2023, label="Городское")
mo = rv.require(t, "1.7", label="Муници- пальные  образо- вания")
# У некоторых регионов одной из колонок нет: прочерк в сборнике — это не ошибка.
districts = rv.value(t, "1.7", label="муници- пальные районы")
okrugs = rv.value(t, "1.7", label="городские округа")
pop_delta = 100.0 * (pop / pop_2010 - 1)

print("=" * 84)
print("ОБЩАЯ СВОДКА: " + P.name.upper())
print("=" * 84)
print("площадь                       %8.1f тыс. км²" % area)
print("население (01.01.2024)        %8.1f тыс. чел." % pop)
print("население (2010)              %8.1f тыс. чел.  (%+.1f%%)" % (pop_2010, pop_delta))
print("городское население (2023)    %8.1f%%" % urban)
print("занятые                       %8.1f тыс. чел." % employed)
print("среднедушевые доходы          %8.0f ₽/мес" % income)
print("средняя зарплата              %8.0f ₽" % wage)
print("ВРП 2023                      %8.0f млрд ₽" % grp)
print("ВРП на душу                   %8.0f ₽" % grp_pc)
print("инвестиции в основной капитал %8.1f млрд ₽  (%.1f%% ВРП)" % (invest, 100 * invest / grp))
print("муниципальные образования     %8.0f  (районов %s, городских округов %s)"
      % (mo, "%.0f" % districts if districts is not None else "—",
         "%.0f" % okrugs if okrugs is not None else "—"))
municipal = municipal_metrics(read_csv(P.mo_population))
if municipal:
    largest = municipal["largest_municipality"]
    print("Население по муниципалитетам на %s: %d территорий; %s — %d чел." % (
        municipal["as_of"], municipal["municipalities"], largest["name"], largest["population"]))

# ---------------------------------------------------------------- секторы
# Подписи столбцов в сборнике разорваны переносами, а местами содержат опечатки
# («Обеспечение электрическое энергией»), поэтому ищем по устойчивым фрагментам.
PRIMARY = {"сельское хозяйство": "Сельское, лесное хозяйство",
           "добыча": "Добыча полезных ископаемых"}
SECONDARY = {"обработка": "Обрабатывающие",
             "энергетика": "электрическ",
             "водоснабжение": "водоснабжение",
             "строительство": "строительств"}


def sectors(table_no):
    """Суммы по секторам с проверкой, что найдены все компоненты."""
    found, missing = {}, []
    for label in list(PRIMARY.values()) + list(SECONDARY.values()):
        v = rv.find(t, table_no, label=label)
        if v is None:
            missing.append(label)
        else:
            found[label] = v
    if missing:
        raise LookupError("табл. %s: не найдены столбцы %s" % (table_no, missing))
    return found


grp_s = sectors("9.4")
emp_s = sectors("3.6")
p_grp = sum(v for k, v in grp_s.items() if k in PRIMARY.values())
s_grp = sum(v for k, v in grp_s.items() if k in SECONDARY.values())
p_emp = sum(v for k, v in emp_s.items() if k in PRIMARY.values())
s_emp = sum(v for k, v in emp_s.items() if k in SECONDARY.values())

print("\nструктура ВРП по секторам (%%):")
print("   первичный  (сельское хозяйство + добыча)          %5.1f" % p_grp)
print("   вторичный  (обработка, энергетика, вода, стройка) %5.1f" % s_grp)
print("   третичный  (все остальные услуги)                 %5.1f" % (100 - p_grp - s_grp))
print("структура занятости по секторам (%%):")
print("   первичный  (сельское хозяйство + добыча)          %5.1f" % p_emp)
print("   вторичный  (обработка, энергетика, вода, стройка) %5.1f" % s_emp)
print("   третичный  (все остальные услуги)                 %5.1f" % (100 - p_emp - s_emp))

# ---------------------------------------------------------------- собственность
# В городах федерального значения часть строк собственности может отсутствовать.
org_total = rv.value(t, "12.4", label="Всего организаций")
org_state = rv.value(t, "12.4", label="государственная")
org_mun = rv.value(t, "12.4", label="муниципальная")
org_priv = rv.value(t, "12.4", label="частная")
turn_total = rv.value(t, "12.7", label="Оборот –  всего")
turn_state = rv.value(t, "12.7", label="государственная")
turn_mun = rv.value(t, "12.7", label="муниципальная")
turn_priv = rv.value(t, "12.7", label="частная")


def share(part, total):
    if part is None or total in (None, 0):
        return None
    return 100 * part / total


print("\nформы собственности:")
print("   организации: частных %s%%, государственных и муниципальных %s%% (всего %s)"
      % (shown(share(org_priv, org_total), ".1f"),
         shown(share((org_state or 0) + (org_mun or 0), org_total), ".1f"),
         shown(org_total)))
print("   оборот:      частных %s%%, государственных и муниципальных %s%% (всего %s млрд ₽)"
      % (shown(share(turn_priv, turn_total), ".1f"),
         shown(share((turn_state or 0) + (turn_mun or 0), turn_total), ".1f"),
         shown(turn_total, ".1f")))

# ---------------------------------------------------------------- файлы
with open(P.overview, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["показатель", "значение", "единица", "источник"])
    for name, val, unit, src in [
        ("площадь", area, "тыс. км²", "табл. 1.1"),
        ("население на 01.01.2024", pop, "тыс. чел.", "табл. 1.1"),
        ("население 2010", pop_2010, "тыс. чел.", "табл. 2.1"),
        ("городское население 2023", urban, "%", "табл. 2.3"),
        ("занятые", employed, "тыс. чел.", "табл. 1.1"),
        ("среднедушевые доходы", income, "₽/мес", "табл. 1.1"),
        ("средняя зарплата", wage, "₽", "табл. 1.1"),
        ("ВРП 2023", grp, "млрд ₽", "табл. 1.1"),
        ("ВРП на душу", grp_pc, "₽", "табл. 9.2, 2023"),
        ("инвестиции", invest, "млрд ₽", "табл. 1.1"),
        ("муниципальные образования", mo, "шт.", "табл. 1.7"),
    ]:
        w.writerow([name, ("%.2f" % val).rstrip("0").rstrip("."), unit, src])
    if municipal:
        src = "Росстат, население по МО, на " + municipal["as_of"]
        w.writerow(["муниципалитеты в выгрузке населения", municipal["municipalities"], "шт.", src])
        w.writerow(["население крупнейшего муниципалитета", int(largest["population"]), "чел.",
                    "%s, %s" % (src, largest["name"])])

with open(P.sectors, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["разрез", "первичный", "вторичный", "третичный"])
    w.writerow(["ВРП, %", "%.1f" % p_grp, "%.1f" % s_grp, "%.1f" % (100 - p_grp - s_grp)])
    w.writerow(["занятость, %", "%.1f" % p_emp, "%.1f" % s_emp, "%.1f" % (100 - p_emp - s_emp)])

print("\nфайлы записаны в %s" % OUT)

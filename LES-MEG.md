# Når lønner det seg å spare vann til i morgen?

**[Åpne den interaktive demoen →](https://sonndre.github.io/norwegian-hydropower/)** · [English](README.md) · [Regneeksempel](docs/dependence.md) · [Gjenskap analysene](docs/release.md)

Et simulert vannkraftverk på 10 MW må bestemme hvor mye det skal produsere hver time før det kjenner morgendagens kraftpriser. Modellen er skrevet i Python og bruker SciPy og HiGHS til lineær optimering. En egen beregning kontrollerer vannbalansen og salgsinntektene.

**[Prøv selv i nettleseren](https://sonndre.github.io/norwegian-hydropower/)** uten innlogging, installasjon eller API-nøkkel.

1. Vil du selge 1 MWh for 60 kroner nå eller vente? Bytt fra **Peaks together** til **Peaks apart**. Forventet verdi av å vente går fra 50 til 100 kroner selv om forventet pris i hver enkelt time er uendret.
2. Gå til **Norwegian case study** og velg **May–Sep 2025**. Åpne **Daily generation and sales**. Den ene planen flyttet 4 MWh fra midnatt til klokken 21 kvelden før. Det ga **4 × (343,12 − 33,74) = 1 237,52 kroner** i økt salgsinntekt.
3. Velg **Winter 2024–25** og **Largest loss**. Se hvordan inntekten den første dagen påvirkes av hvor mye vann kraftverket sparer til den neste.

**Uten nett.** Velg **Code → Download ZIP** på GitHub. Pakk ut filen og åpne `docs/index.html` i en nettleser med JavaScript aktivert.

## Tre funn

- I [Midt-Norge våren og sommeren 2025](results/dependence/summary.md) ga det **5 154,74 kroner mer** å bevare sammenhengen mellom timene i prisprognosen enn å stokke om prisene i hver time. En enkel regel om å ha 4 MWh igjen i magasinet ved midnatt slo begge modellene. Alle tre solgte 12 768 MWh.
- [Vinteren 2024–25](results/winter/summary.md) beskrev de 14 scenarioene neste prognoseoppdatering bedre enn gjennomsnittet alene. Likevel ga de 4 506,60 kroner mindre i salgsinntekter. Det er prisene ved levering som avgjør hva kraftverket får betalt.
- I [NO5 fra april til september 2025](results/no5-2025-04-09/summary.md) ga en plan basert på prisene uken før 132 835,22 kroner mer enn en fast plan fra januar. Mesteparten av forskjellen kom i mai.

## Slik kontrollerer du resultatene

Kjør `python -S verify_portfolio.py` fra prosjektmappen. Programmet går gjennom 343 døgn og 483 perioder der to planer starter og slutter med like mye vann. Dermed får ingen av dem en fordel ved å tømme magasinet. [Veiledningen](docs/release.md) viser hvordan du kan gjenskape timeplanene med de opprinnelige prisene.

Kraftverket er fiktivt. Beregningene bruker [historiske priser](DATA-SOURCES.md), fast tilsig og ingen driftskostnader. Tallene viser simulerte salgsinntekter før kostnader.

Jeg brukte KI som støtte til programmering, testing, analyse og dokumentasjon.

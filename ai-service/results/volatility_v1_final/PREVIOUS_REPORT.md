# LIVE_VALIDATION_REPORT — har-lad-v1

**Projet :** AtlasQuant — AI Service (Volatility Forecast Indicator)
**Modèle :** HAR-LAD (`har-lad-v1`)
**Date du rapport :** 2026-12-07
**Verdict :** **PASS** (4/4 conditions validées)

---

## 1. Périmètre

| Élément | Valeur |
|---|---|
| Fenêtre de logging | 2026-10-10T22:00 → 2026-12-07T07:00 |
| Heures loggées | 1378 (1342 live, 36 backfill) |
| Heures évaluées | 1354 (24 pas encore évaluables) |
| Durée d'évaluation | 56.4 jours (~8 semaines) |
| Disponibilité (live) | 97.4 % |
| Script d'évaluation | `ai-service/src/evaluate_live.py` |
| Données | `ai-service/data/live/{candles,forecasts,run_log}.csv` |

## 2. Résultats

### MAE (plus bas = mieux)

| Modèle | MAE |
|---|---|
| **HAR-LAD** | **0.001954** |
| HAR-RV | 0.001973 |
| Persistence | 0.002432 |

- HAR-LAD vs Persistence : **+19.7 %**
- HAR-LAD / HAR-RV (ratio MAE) : **0.991** (écart ≈ 0.96 %)

### Intervalles de confiance 95 % (block bootstrap, blocs de 24 h)

| Comparaison | IC 95 % | Lecture |
|---|---|---|
| vs Persistence | [+4.7 %, +29.4 %] | Supériorité statistiquement établie |
| vs HAR-RV | [-4.7 %, +6.3 %] | Non significatif (l'IC contient 0) |

### Calibration et autres métriques

| Métrique | Valeur |
|---|---|
| range_90 coverage | 85.5 % |
| Bias | -18.2 % |
| QLIKE HAR-LAD | 0.700 |
| QLIKE HAR-RV | 0.568 |

## 3. Conditions de validation

| # | Condition | Résultat | Statut |
|---|---|---|---|
| 1 | Bat la persistence | +19.7 % | PASS |
| 2 | MAE ≤ 1.02 × HAR-RV | 0.991 | PASS |
| 3 | Coverage entre 80 % et 95 % | 85.5 % | PASS |
| 4 | Disponibilité ≥ 95 % | 97.4 % | PASS |

## 4. Claims autorisés et non autorisés

**Autorisé :**
- HAR-LAD est meilleur que la persistence, avec un résultat statistiquement établi.
- HAR-LAD est comparable à HAR-RV (non-inferiority validée par la condition 2).

**Non autorisé :**
- « HAR-LAD est meilleur que HAR-RV » : non démontré (IC contient 0, QLIKE en faveur de HAR-RV).
- Toute utilisation pour du position sizing automatique ou du trading automatique : non validée.

## 5. Limites connues

1. **Bias de -18.2 %.** Le modèle sous-estime en moyenne la volatilité réalisée. Hypothèse de travail : la loss LAD cible la médiane de RV, et la distribution de RV étant asymétrique (skewed), la médiane est inférieure à la moyenne. Cette hypothèse reste à confirmer.
2. **QLIKE défavorable** (0.700 vs 0.568). QLIKE pénalise fortement le sous-forecasting, ce qui est cohérent avec le bias ci-dessus.
3. **Coverage 85.5 %** pour un intervalle nominal de 90 %. Acceptée par le protocole (80–95 %), mais en dessous de la cible nominale.
4. **Supériorité sur HAR-RV non démontrée** sur cette fenêtre de 8 semaines.

## 6. Points à vérifier avant archivage définitif

- [ ] Confirmer si les 36 heures de backfill sont incluses dans les 1354 heures évaluées. Si oui, relancer l'évaluation en les excluant et documenter l'écart.
- [ ] Confirmer que `run_log.csv` est final (le merge `anomaly-shadow-log` a ajouté 3 CSVs juste avant l'évaluation) et qu'il n'est plus modifié.
- [ ] Vérifier la reproductibilité : relancer `evaluate_live.py` sur les CSVs gelés et comparer la sortie.

## 7. Décisions

| Composant | Décision |
|---|---|
| Live validation | GO |
| Volatility Forecast Indicator (Beta) | GO |
| Supériorité statistique sur HAR-RV | Non démontrée |
| Position sizing automatique | NO-GO |
| Trading automatique | Non validé |
| Lancement commercial | Audit préalable nécessaire |

## 8. Prochaines étapes

1. Geler les données (SHA256) et la sortie d'évaluation.
2. Taguer `har-lad-v1`.
3. Analyser le bias : documenter l'indicateur comme *median forecast*, ou tester un facteur de calibration estimé sur une période séparée (jamais sur les mêmes 8 semaines).
4. Audit sécurité et fiabilité de l'API.
5. Intégrer l'indicateur dans le dashboard (Beta).
6. Mettre en place le monitoring continu et les alertes.

## 9. Traçabilité

| Élément | Valeur |
|---|---|
| Commit | har-lad-v1 (1ee7e4e) |
| Tag | `har-lad-v1` |
| Checksums | `ai-service/data/live/SHA256SUMS.txt` |
| Sortie d'évaluation | `ai-service/data/live/eval_2026-12-07.txt` |

> Ce rapport est basé sur la sortie de `evaluate_live.py`. Ce n'est pas un audit indépendant du code ni des données.


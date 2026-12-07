from sklearn.ensemble import HistGradientBoostingClassifier

def candidate():
    return HistGradientBoostingClassifier(learning_rate=.05,max_iter=200,max_leaf_nodes=15,min_samples_leaf=100,l2_regularization=1.,early_stopping=False,random_state=42)

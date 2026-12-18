import re
def norm_head(s):
    return re.sub(r'[^a-z]', '', s.lower().replace('’', "'"))
t = norm_head('CONCOMITTANT MEDICATION')
r = norm_head('CONCOMITANT MEDICATION')
print('Template:', t)
print('Rulebook:', r)
print('Match:', t == r)
import numpy
def get_dot(vec_a, vec_b):
    sum = 0
    if len(vec_a) != len(vec_b):
        raise ValueError('两个向量必定徐维度相同')

    for x, y in vec_a, vec_b:
        sum += x*y
    return sum

def get_norm(vec):
    sum = 0
    for i in vec:
        sum += i*i
    return sum.numpy.sqrt()

def cosine_similarity(vec_a, vec_b):
    result = get_dot(vec_a.vec_a, vec_b)/(get_norm(vec_a)*get_norm(vec_b))
    print(result)

vec_a = [1,0]
vec_b = [0,1]
print(cosine_similarity(vec_a, vec_b))


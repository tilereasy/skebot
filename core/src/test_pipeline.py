from lua_pipeline import LuaPipeline

p = LuaPipeline()
result = p.run("напиши функцию которая считает факториал числа", skip_review=True)

# Проверим валидатор отдельно
from lua_validator import LuaValidator
v = LuaValidator()
r = v.validate(result.code)
print("Validator errors:", r.errors)
print()
print("Code:")
print(result.code)
import pandas as pd
import numpy as np
import re

# =========================
# 0. 基本参数
# =========================
file_path = r"E:\LLM patient information extracting and matching\Real world data judgement\示例数据1.xlsx"
output_path = r"E:\LLM patient information extracting and matching\Real world data judgement\示例数据1_清洗版.xlsx"

MAIN_SHEET = "患者基本信息"
SPECIAL_SHEET = "检验结果"
KEY_COLS = ["患者编号", "就诊编号"]


# =========================
# 1. 通用工具函数
# =========================
def clean_text(x):
    """清理单个文本值：去前后空格、换行、连续空格"""
    if pd.isna(x):
        return ""
    x = str(x).replace("\n", " ").replace("\r", " ").strip()
    x = re.sub(r"\s+", " ", x)
    return x


def clean_col_name(col):
    """清理列名"""
    col = clean_text(col)
    col = col.replace("（", "(").replace("）", ")")
    col = col.replace("：", ":")
    return col


def normalize_key_value(x):
    """
    统一主键值格式：
    - 去空格
    - 把类似 123.0 转成 123
    - 空字符串转为缺失
    """
    if pd.isna(x):
        return pd.NA

    x = str(x).strip()

    if x == "":
        return pd.NA

    # 如果是像 123.0 这样的编号，转成 123
    if re.fullmatch(r"\d+\.0", x):
        x = x[:-2]

    return x


def drop_empty_rows_cols(df):
    """删除全空行、全空列"""
    df = df.dropna(axis=0, how="all")
    df = df.dropna(axis=1, how="all")
    return df


def normalize_key_cols(df, sheet_name):
    """统一主键列名和主键值"""
    df.columns = [clean_col_name(c) for c in df.columns]

    missing = [c for c in KEY_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"sheet【{sheet_name}】缺少主键列: {missing}")

    for col in KEY_COLS:
        df[col] = df[col].apply(normalize_key_value)

    # 主键缺失记录可按需要删除；这里先直接删除
    df = df.dropna(subset=KEY_COLS)

    return df


def check_key_unique(df, sheet_name):
    """检查联合主键是否唯一"""
    dup_mask = df.duplicated(subset=KEY_COLS, keep=False)
    dup_count = dup_mask.sum()

    if dup_count > 0:
        dup_rows = df.loc[dup_mask, KEY_COLS].sort_values(KEY_COLS)
        raise ValueError(
            f"sheet【{sheet_name}】联合主键不唯一，重复行数: {dup_count}\n"
            f"重复主键示例:\n{dup_rows.head(10)}"
        )


def add_sheet_prefix(df, sheet_name):
    """除主键外，所有业务列加上 sheet名前缀"""
    prefix = clean_col_name(sheet_name)

    rename_map = {}
    for col in df.columns:
        if col in KEY_COLS:
            continue
        rename_map[col] = f"{prefix}_{col}"

    df = df.rename(columns=rename_map)
    return df, rename_map


def ensure_no_duplicate_columns(df, sheet_name):
    """检查列名是否重复"""
    dup_cols = pd.Index(df.columns)[pd.Index(df.columns).duplicated()].tolist()
    if dup_cols:
        raise ValueError(f"sheet【{sheet_name}】存在重复列名: {dup_cols}")


def build_field_dict(sheet_name, rename_map):
    """生成字段说明表"""
    rows = []
    for old_col, new_col in rename_map.items():
        rows.append({
            "来源sheet": sheet_name,
            "原始变量名": old_col,
            "输出变量名": new_col
        })
    return pd.DataFrame(rows)


# =========================
# 2. 处理普通 sheet
# =========================
def process_normal_sheet(file_path, sheet_name):
    df = pd.read_excel(
        file_path,
        sheet_name=sheet_name,
        header=0
    )

    df = drop_empty_rows_cols(df)
    df.columns = [clean_col_name(c) for c in df.columns]
    df = normalize_key_cols(df, sheet_name)
    check_key_unique(df, sheet_name)

    # 业务列加前缀
    df, rename_map = add_sheet_prefix(df, sheet_name)
    ensure_no_duplicate_columns(df, sheet_name)

    field_dict = build_field_dict(sheet_name, rename_map)
    return df, field_dict


# =========================
# 3. 单独处理“检验结果”
# =========================
def flatten_multiindex_columns(columns):
    """
    将两层表头压平成单层列名
    规则：
    - 忽略空值和 Unnamed
    - 两层用 "_" 连接
    - 如果只剩一个有效层，就直接用该层
    """
    flat_cols = []

    for col in columns:
        # col 是 tuple，例如 ('血常规', '白细胞')
        levels = []
        for x in col:
            x = clean_text(x)
            if x == "":
                continue
            if x.startswith("Unnamed:"):
                continue
            levels.append(x)

        if len(levels) == 0:
            flat_name = "未命名字段"
        else:
            flat_name = "_".join(levels)

        flat_name = clean_col_name(flat_name)
        flat_cols.append(flat_name)

    return flat_cols


def process_special_sheet(file_path, sheet_name):
    df = pd.read_excel(
        file_path,
        sheet_name=sheet_name,
        header=[0, 1]
    )

    df = drop_empty_rows_cols(df)

    # 压平两层列名
    df.columns = flatten_multiindex_columns(df.columns)

    # 压平后再次检查主键是否还在
    df = normalize_key_cols(df, sheet_name)
    check_key_unique(df, sheet_name)

    # 除主键外加前缀：检验结果_
    df, rename_map = add_sheet_prefix(df, sheet_name)
    ensure_no_duplicate_columns(df, sheet_name)

    field_dict = build_field_dict(sheet_name, rename_map)
    return df, field_dict


# =========================
# 4. merge 后校验
# =========================
def merge_with_check(master_df, df_to_merge, sheet_name):
    before_rows = len(master_df)
    before_cols = master_df.shape[1]

    merged = master_df.merge(
        df_to_merge,
        on=KEY_COLS,
        how="left",
        validate="one_to_one",
        indicator=True
    )

    after_rows = len(merged)
    after_cols = merged.shape[1]

    # 匹配情况
    match_counts = merged["_merge"].value_counts(dropna=False).to_dict()
    matched_rows = match_counts.get("both", 0)
    unmatched_rows = match_counts.get("left_only", 0)

    print(f"\n正在合并 sheet: {sheet_name}")
    print(f"合并前行数: {before_rows}, 合并后行数: {after_rows}")
    print(f"合并前列数: {before_cols}, 合并后列数: {after_cols}")
    print(f"匹配成功行数: {matched_rows}")
    print(f"主表未匹配行数: {unmatched_rows}")

    if before_rows != after_rows:
        raise ValueError(f"合并 sheet【{sheet_name}】后行数发生变化，请检查主键唯一性。")

    # 检查合并后主键是否仍唯一
    check_key_unique(merged.drop(columns=["_merge"]), f"合并后-{sheet_name}")

    merged = merged.drop(columns=["_merge"])
    return merged


# =========================
# 5. 主流程
# =========================
def main():
    # 1. 读取整个 Excel，拿到所有 sheet 名
    xls = pd.ExcelFile(file_path)
    all_sheets = xls.sheet_names
    print("工作簿中的所有 sheet：", all_sheets)

    if MAIN_SHEET not in all_sheets:
        raise ValueError(f"未找到主表 sheet【{MAIN_SHEET}】")
    if SPECIAL_SHEET not in all_sheets:
        raise ValueError(f"未找到特殊 sheet【{SPECIAL_SHEET}】")

    normal_sheets = [s for s in all_sheets if s not in [MAIN_SHEET, SPECIAL_SHEET]]

    # 2. 先处理 患者基本信息，做成标准主表
    master_df, main_dict = process_normal_sheet(file_path, MAIN_SHEET)

    # 字段说明表先收集主表
    field_dict_list = [main_dict]

    # 3. 遍历其余普通 sheet，逐个标准化 + 5/6. 逐个 left merge 并校验
    for sheet_name in normal_sheets:
        df_sheet, field_dict = process_normal_sheet(file_path, sheet_name)
        field_dict_list.append(field_dict)
        master_df = merge_with_check(master_df, df_sheet, sheet_name)

    # 4. 单独处理 检验结果，压平两层表头
    special_df, special_dict = process_special_sheet(file_path, SPECIAL_SHEET)
    field_dict_list.append(special_dict)

    # 5/6. 合并 检验结果 并校验
    master_df = merge_with_check(master_df, special_df, SPECIAL_SHEET)

    # 7. 输出总宽表 + 字段说明表
    field_dict_df = pd.concat(field_dict_list, ignore_index=True)

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        master_df.to_excel(writer, sheet_name="总宽表", index=False)
        field_dict_df.to_excel(writer, sheet_name="字段说明表", index=False)

    print("\n处理完成。")
    print(f"总宽表行列: {master_df.shape}")
    print(f"输出文件: {output_path}")


if __name__ == "__main__":
    main()

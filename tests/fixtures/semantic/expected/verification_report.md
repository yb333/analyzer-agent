# 数据验证报告

- 范围：全表｜执行时间：2026-12-18 10:00:00｜行数：400
- 必验项：全字段剖析 齐｜粒度 齐 → **已验证**

## 粒度
- (cust_id, data_date)［依据 dq_unique、pk］：去重后 400 行 / 总 400 行 → 成立（唯一）
- (cert_no, data_date)［依据 dq_unique、unique］：去重后 400 行 / 总 400 行 → 成立（唯一）
- (region_id)［依据 window_partition］：去重后 7 行 / 总 400 行 → 不成立（有重复）

## 属性形态（按数据）
- 常量列（取值只有一个）：region_lvl, etl_cycle, etl_time, data_src, del_flag
- 二值列（像标志）：cust_type, cust_type_name, is_hold_dep, is_hold_wea, is_hold_fnd, is_hold_loa, is_hold_ins, is_hold_bon, is_hold_dep_12m, is_hold_wea_12m, is_hold_fnd_12m, is_hold_loa_12m, is_hold_ins_12m, is_hold_bon_12m, is_risk_cust

## 分类取值（实际）
- cust_type：C×210, P×190
- cust_type_name：企业×210, 个人×190；逻辑里结果取值 ['个人', '企业', '未知']（判断列 cust_type），实际多出 无、未见 ['未知']
- region_lvl：1×400
- is_hold_dep：1×207, 0×193
- is_hold_wea：0×208, 1×192
- is_hold_fnd：0×204, 1×196
- is_hold_loa：1×208, 0×192
- is_hold_ins：0×224, 1×176
- is_hold_bon：1×202, 0×198
- is_hold_dep_12m：0×222, 1×178；逻辑里结果取值 ['0', '1']（判断列 prod_code），实际多出 无、未见 无
- is_hold_wea_12m：1×219, 0×181；逻辑里结果取值 ['0', '1']（判断列 prod_code），实际多出 无、未见 无
- is_hold_fnd_12m：1×221, 0×179；逻辑里结果取值 ['0', '1']（判断列 prod_code），实际多出 无、未见 无
- is_hold_loa_12m：0×212, 1×188；逻辑里结果取值 ['0', '1']（判断列 prod_code），实际多出 无、未见 无
- is_hold_ins_12m：1×200, 0×200；逻辑里结果取值 ['0', '1']（判断列 prod_code），实际多出 无、未见 无
- is_hold_bon_12m：1×224, 0×176；逻辑里结果取值 ['0', '1']（判断列 prod_code），实际多出 无、未见 无
- cust_lvl：A×106, D×101, C×100, B×93
- is_risk_cust：N×217, Y×183；逻辑里结果取值 ['N', 'Y']（判断列 risk_flag），实际多出 无、未见 无
- del_flag：0×400

## 引用完整性
- R001：孤儿行 0｜被引用键唯一：True（去重 100 / 100 行）
- R002：孤儿行 0｜被引用键唯一：True（去重 7 / 7 行）

"""Data provider: live Eastmoney/Tiantian Fund public APIs + cache + realistic demo universe."""

from __future__ import annotations

import datetime as _dt
import json
import math
import random
import re
import threading
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from .metrics import compute_metrics, mean, std
from .storage import load_market_cache, save_market_cache

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Referer": "https://fund.eastmoney.com/",
}

# Representative Alipay-available A-share mutual funds (real 6-digit codes)
FUND_CATALOG: List[Dict[str, Any]] = [
    {
        "code": "110020", "name": "易方达沪深300ETF联接A", "type": "指数型", "sector": "宽基指数",
        "company": "易方达", "manager": "余海燕", "scale_yi": 238.5, "mgmt_fee": 0.0015, "custody_fee": 0.0005,
        "c_service_fee": 0.0010, "base_nav": 1.62, "drift": 0.065, "vol": 0.175, "beta": 0.99, "seed": 101,
        "top_holdings": [
            {"code": "600519", "name": "贵州茅台", "industry": "白酒消费", "weight": 0.056},
            {"code": "300750", "name": "宁德时代", "industry": "新能源", "weight": 0.036},
            {"code": "601318", "name": "中国平安", "industry": "非银金融", "weight": 0.029},
            {"code": "600036", "name": "招商银行", "industry": "银行红利", "weight": 0.027},
            {"code": "600900", "name": "长江电力", "industry": "公用红利", "weight": 0.024},
            {"code": "000333", "name": "美的集团", "industry": "家电制造", "weight": 0.021},
            {"code": "601899", "name": "紫金矿业", "industry": "有色资源", "weight": 0.019},
        ],
    },
    {
        "code": "005827", "name": "易方达蓝筹精选混合", "type": "混合型", "sector": "大盘蓝筹",
        "company": "易方达", "manager": "张坤", "scale_yi": 412.0, "mgmt_fee": 0.012, "custody_fee": 0.002,
        "c_service_fee": 0.004, "base_nav": 1.94, "drift": 0.085, "vol": 0.23, "beta": 1.05, "seed": 102,
        "top_holdings": [
            {"code": "600519", "name": "贵州茅台", "industry": "白酒消费", "weight": 0.098},
            {"code": "000858", "name": "五粮液", "industry": "白酒消费", "weight": 0.095},
            {"code": "000568", "name": "泸州老窖", "industry": "白酒消费", "weight": 0.092},
            {"code": "600809", "name": "山西汾酒", "industry": "白酒消费", "weight": 0.068},
            {"code": "600887", "name": "伊利股份", "industry": "白酒消费", "weight": 0.045},
            {"code": "601888", "name": "中国中免", "industry": "免税消费", "weight": 0.038},
        ],
    },
    {
        "code": "161725", "name": "招商中证白酒指数(LOF)A", "type": "指数型", "sector": "白酒消费",
        "company": "招商基金", "manager": "侯昊", "scale_yi": 438.2, "mgmt_fee": 0.010, "custody_fee": 0.0022,
        "c_service_fee": 0.004, "base_nav": 0.94, "drift": 0.072, "vol": 0.285, "beta": 1.12, "seed": 103,
        "top_holdings": [
            {"code": "600519", "name": "贵州茅台", "industry": "白酒消费", "weight": 0.152},
            {"code": "000858", "name": "五粮液", "industry": "白酒消费", "weight": 0.148},
            {"code": "600809", "name": "山西汾酒", "industry": "白酒消费", "weight": 0.141},
            {"code": "000568", "name": "泸州老窖", "industry": "白酒消费", "weight": 0.136},
        ],
    },
    {
        "code": "000311", "name": "景顺长城沪深300指数增强A", "type": "指数型", "sector": "宽基增强",
        "company": "景顺长城", "manager": "黎海威", "scale_yi": 112.4, "mgmt_fee": 0.008, "custody_fee": 0.0015,
        "c_service_fee": 0.003, "base_nav": 2.68, "drift": 0.112, "vol": 0.182, "beta": 0.98, "seed": 104,
        "top_holdings": [
            {"code": "600519", "name": "贵州茅台", "industry": "白酒消费", "weight": 0.052},
            {"code": "600036", "name": "招商银行", "industry": "银行红利", "weight": 0.039},
            {"code": "300750", "name": "宁德时代", "industry": "新能源", "weight": 0.038},
            {"code": "000333", "name": "美的集团", "industry": "家电制造", "weight": 0.031},
            {"code": "601318", "name": "中国平安", "industry": "非银金融", "weight": 0.029},
            {"code": "601088", "name": "中国神华", "industry": "煤炭红利", "weight": 0.022},
        ],
    },
    {
        "code": "007300", "name": "国联安中证全指半导体ETF联接A", "type": "指数型", "sector": "科技半导体",
        "company": "国联安", "manager": "黄欣", "scale_yi": 96.8, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.004, "base_nav": 1.72, "drift": 0.155, "vol": 0.345, "beta": 1.28, "seed": 105,
        "top_holdings": [
            {"code": "688981", "name": "中芯国际", "industry": "半导体", "weight": 0.098},
            {"code": "688041", "name": "海光信息", "industry": "半导体", "weight": 0.092},
            {"code": "002371", "name": "北方华创", "industry": "半导体", "weight": 0.089},
            {"code": "300308", "name": "中际旭创", "industry": "通信AI", "weight": 0.056},
        ],
    },
    {
        "code": "320007", "name": "诺安成长混合", "type": "混合型", "sector": "科技半导体",
        "company": "诺安基金", "manager": "刘慧影", "scale_yi": 182.3, "mgmt_fee": 0.012, "custody_fee": 0.002,
        "c_service_fee": 0.005, "base_nav": 1.66, "drift": 0.125, "vol": 0.385, "beta": 1.32, "seed": 106,
        "top_holdings": [
            {"code": "002371", "name": "北方华创", "industry": "半导体", "weight": 0.096},
            {"code": "688981", "name": "中芯国际", "industry": "半导体", "weight": 0.094},
            {"code": "688041", "name": "海光信息", "industry": "半导体", "weight": 0.088},
            {"code": "002475", "name": "立讯精密", "industry": "消费电子", "weight": 0.042},
        ],
    },
    {
        "code": "003095", "name": "中欧医疗健康混合A", "type": "混合型", "sector": "医药医疗",
        "company": "中欧基金", "manager": "葛兰", "scale_yi": 318.6, "mgmt_fee": 0.012, "custody_fee": 0.002,
        "c_service_fee": 0.005, "base_nav": 1.82, "drift": 0.045, "vol": 0.255, "beta": 0.92, "seed": 107,
        "top_holdings": [
            {"code": "600276", "name": "恒瑞医药", "industry": "医药医疗", "weight": 0.095},
            {"code": "300760", "name": "迈瑞医疗", "industry": "医药医疗", "weight": 0.092},
            {"code": "603259", "name": "药明康德", "industry": "医药医疗", "weight": 0.084},
        ],
    },
    {
        "code": "001975", "name": "景顺长城环保优势股票", "type": "股票型", "sector": "红利均衡",
        "company": "景顺长城", "manager": "杨锐文", "scale_yi": 78.4, "mgmt_fee": 0.012, "custody_fee": 0.002,
        "c_service_fee": 0.004, "base_nav": 2.15, "drift": 0.132, "vol": 0.165, "beta": 0.78, "seed": 108,
        "top_holdings": [
            {"code": "600900", "name": "长江电力", "industry": "公用红利", "weight": 0.072},
            {"code": "600406", "name": "国电南瑞", "industry": "电网设备", "weight": 0.068},
            {"code": "000333", "name": "美的集团", "industry": "家电制造", "weight": 0.061},
            {"code": "600309", "name": "万华化学", "industry": "化工材料", "weight": 0.055},
        ],
    },
    {
        "code": "009051", "name": "易方达中证红利ETF联接A", "type": "指数型", "sector": "银行红利",
        "company": "易方达", "manager": "林伟斌", "scale_yi": 146.0, "mgmt_fee": 0.0015, "custody_fee": 0.0005,
        "c_service_fee": 0.0020, "base_nav": 1.38, "drift": 0.118, "vol": 0.132, "beta": 0.56, "seed": 109,
        "top_holdings": [
            {"code": "601088", "name": "中国神华", "industry": "煤炭红利", "weight": 0.068},
            {"code": "601398", "name": "工商银行", "industry": "银行红利", "weight": 0.062},
            {"code": "600036", "name": "招商银行", "industry": "银行红利", "weight": 0.058},
            {"code": "600900", "name": "长江电力", "industry": "公用红利", "weight": 0.055},
        ],
    },
    {
        "code": "012769", "name": "华夏中证动漫游戏ETF联接C", "type": "指数型", "sector": "通信AI",
        "company": "华夏基金", "manager": "徐猛", "scale_yi": 42.6, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.003, "base_nav": 1.24, "drift": 0.165, "vol": 0.365, "beta": 1.22, "seed": 110,
        "top_holdings": [
            {"code": "002230", "name": "科大讯飞", "industry": "通信AI", "weight": 0.072},
            {"code": "300308", "name": "中际旭创", "industry": "通信AI", "weight": 0.058},
            {"code": "002415", "name": "海康威视", "industry": "电子科技", "weight": 0.045},
        ],
    },
    {
        "code": "001618", "name": "天弘中证电子ETF联接A", "type": "指数型", "sector": "电子科技",
        "company": "天弘基金", "manager": "林心龙", "scale_yi": 64.5, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.0025, "base_nav": 1.45, "drift": 0.128, "vol": 0.278, "beta": 1.18, "seed": 111,
        "top_holdings": [
            {"code": "002475", "name": "立讯精密", "industry": "消费电子", "weight": 0.082},
            {"code": "002415", "name": "海康威视", "industry": "电子科技", "weight": 0.068},
            {"code": "688981", "name": "中芯国际", "industry": "半导体", "weight": 0.061},
            {"code": "002371", "name": "北方华创", "industry": "半导体", "weight": 0.054},
        ],
    },
    {
        "code": "004854", "name": "广发中证全指汽车指数A", "type": "指数型", "sector": "新能源",
        "company": "广发基金", "manager": "陆志明", "scale_yi": 31.2, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.003, "base_nav": 1.56, "drift": 0.138, "vol": 0.268, "beta": 1.09, "seed": 112,
        "top_holdings": [
            {"code": "002594", "name": "比亚迪", "industry": "新能源", "weight": 0.135},
            {"code": "300750", "name": "宁德时代", "industry": "新能源", "weight": 0.072},
            {"code": "000333", "name": "美的集团", "industry": "家电制造", "weight": 0.032},
        ],
    },
    {
        "code": "012832", "name": "南方中证新能源ETF联接A", "type": "指数型", "sector": "新能源",
        "company": "南方基金", "manager": "龚涛", "scale_yi": 49.5, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.0025, "base_nav": 0.86, "drift": 0.052, "vol": 0.305, "beta": 1.15, "seed": 113,
        "top_holdings": [
            {"code": "300750", "name": "宁德时代", "industry": "新能源", "weight": 0.125},
            {"code": "601012", "name": "隆基绿能", "industry": "新能源", "weight": 0.078},
            {"code": "600406", "name": "国电南瑞", "industry": "电网设备", "weight": 0.064},
            {"code": "002594", "name": "比亚迪", "industry": "新能源", "weight": 0.058},
        ],
    },
    {
        "code": "001595", "name": "天弘中证银行ETF联接C", "type": "指数型", "sector": "银行红利",
        "company": "天弘基金", "manager": "陈瑶", "scale_yi": 88.9, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.0025, "base_nav": 1.41, "drift": 0.125, "vol": 0.145, "beta": 0.58, "seed": 114,
        "top_holdings": [
            {"code": "600036", "name": "招商银行", "industry": "银行红利", "weight": 0.142},
            {"code": "601398", "name": "工商银行", "industry": "银行红利", "weight": 0.128},
            {"code": "601318", "name": "中国平安", "industry": "非银金融", "weight": 0.042},
        ],
    },
    {
        "code": "006751", "name": "华宝券商ETF联接A", "type": "指数型", "sector": "非银金融",
        "company": "华宝基金", "manager": "丰晨成", "scale_yi": 72.1, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.003, "base_nav": 1.32, "drift": 0.098, "vol": 0.312, "beta": 1.35, "seed": 115,
        "top_holdings": [
            {"code": "300059", "name": "东方财富", "industry": "非银金融", "weight": 0.146},
            {"code": "600030", "name": "中信证券", "industry": "非银金融", "weight": 0.138},
            {"code": "601318", "name": "中国平安", "industry": "非银金融", "weight": 0.045},
        ],
    },
    {
        "code": "005693", "name": "广发中证军工ETF联接A", "type": "指数型", "sector": "高端军工",
        "company": "广发基金", "manager": "霍华明", "scale_yi": 58.3, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.003, "base_nav": 1.19, "drift": 0.095, "vol": 0.285, "beta": 1.08, "seed": 116,
        "top_holdings": [
            {"code": "600760", "name": "中航沈飞", "industry": "高端军工", "weight": 0.092},
            {"code": "002415", "name": "海康威视", "industry": "电子科技", "weight": 0.048},
        ],
    },
    {
        "code": "160717", "name": "嘉实中证500ETF联接A", "type": "指数型", "sector": "宽基指数",
        "company": "嘉实基金", "manager": "何如", "scale_yi": 134.5, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.0025, "base_nav": 1.54, "drift": 0.088, "vol": 0.228, "beta": 1.08, "seed": 117,
        "top_holdings": [
            {"code": "600406", "name": "国电南瑞", "industry": "电网设备", "weight": 0.022},
            {"code": "300308", "name": "中际旭创", "industry": "通信AI", "weight": 0.021},
            {"code": "600309", "name": "万华化学", "industry": "化工材料", "weight": 0.019},
        ],
    },
    {
        "code": "011860", "name": "华夏中证1000ETF联接A", "type": "指数型", "sector": "宽基指数",
        "company": "华夏基金", "manager": "赵宗庭", "scale_yi": 94.2, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.003, "base_nav": 1.28, "drift": 0.106, "vol": 0.268, "beta": 1.16, "seed": 118,
        "top_holdings": [
            {"code": "002230", "name": "科大讯飞", "industry": "通信AI", "weight": 0.015},
            {"code": "600760", "name": "中航沈飞", "industry": "高端军工", "weight": 0.013},
        ],
    },
    {
        "code": "000991", "name": "工银前沿医疗股票A", "type": "股票型", "sector": "医药医疗",
        "company": "工银瑞信", "manager": "赵蓓", "scale_yi": 108.4, "mgmt_fee": 0.012, "custody_fee": 0.002,
        "c_service_fee": 0.004, "base_nav": 2.34, "drift": 0.078, "vol": 0.242, "beta": 0.88, "seed": 119,
        "top_holdings": [
            {"code": "600276", "name": "恒瑞医药", "industry": "医药医疗", "weight": 0.098},
            {"code": "300760", "name": "迈瑞医疗", "industry": "医药医疗", "weight": 0.094},
            {"code": "603259", "name": "药明康德", "industry": "医药医疗", "weight": 0.062},
        ],
    },
    {
        "code": "001508", "name": "富国新动力灵活配置混合A", "type": "混合型", "sector": "大盘蓝筹",
        "company": "富国基金", "manager": "于洋", "scale_yi": 64.0, "mgmt_fee": 0.012, "custody_fee": 0.002,
        "c_service_fee": 0.004, "base_nav": 2.86, "drift": 0.122, "vol": 0.195, "beta": 0.90, "seed": 120,
        "top_holdings": [
            {"code": "600519", "name": "贵州茅台", "industry": "白酒消费", "weight": 0.071},
            {"code": "300750", "name": "宁德时代", "industry": "新能源", "weight": 0.066},
            {"code": "601899", "name": "紫金矿业", "industry": "有色资源", "weight": 0.059},
            {"code": "000333", "name": "美的集团", "industry": "家电制造", "weight": 0.052},
        ],
    },
    {
        "code": "007119", "name": "睿远成长价值混合A", "type": "混合型", "sector": "大盘蓝筹",
        "company": "睿远基金", "manager": "傅鹏博", "scale_yi": 196.4, "mgmt_fee": 0.012, "custody_fee": 0.002,
        "c_service_fee": 0.004, "base_nav": 1.48, "drift": 0.092, "vol": 0.215, "beta": 0.94, "seed": 121,
        "top_holdings": [
            {"code": "300750", "name": "宁德时代", "industry": "新能源", "weight": 0.088},
            {"code": "002475", "name": "立讯精密", "industry": "消费电子", "weight": 0.076},
            {"code": "600309", "name": "万华化学", "industry": "化工材料", "weight": 0.068},
            {"code": "600036", "name": "招商银行", "industry": "银行红利", "weight": 0.044},
        ],
    },
    {
        "code": "004303", "name": "华夏中证5G通信主题ETF联接A", "type": "指数型", "sector": "通信AI",
        "company": "华夏基金", "manager": "李俊", "scale_yi": 51.8, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.003, "base_nav": 1.78, "drift": 0.168, "vol": 0.315, "beta": 1.24, "seed": 122,
        "top_holdings": [
            {"code": "300308", "name": "中际旭创", "industry": "通信AI", "weight": 0.145},
            {"code": "002475", "name": "立讯精密", "industry": "消费电子", "weight": 0.112},
            {"code": "002230", "name": "科大讯飞", "industry": "通信AI", "weight": 0.064},
        ],
    },
    {
        "code": "000171", "name": "易方达裕丰回报债券", "type": "债券型", "sector": "固收防御",
        "company": "易方达", "manager": "张清华", "scale_yi": 286.0, "mgmt_fee": 0.004, "custody_fee": 0.001,
        "c_service_fee": 0.002, "base_nav": 1.56, "drift": 0.048, "vol": 0.036, "beta": 0.12, "seed": 123,
        "top_holdings": [
            {"code": "600900", "name": "长江电力", "industry": "公用红利", "weight": 0.025},
            {"code": "601088", "name": "中国神华", "industry": "煤炭红利", "weight": 0.018},
        ],
    },
    {
        "code": "004672", "name": "易方达安悦超短债A", "type": "债券型", "sector": "固收防御",
        "company": "易方达", "manager": "梁莹", "scale_yi": 168.0, "mgmt_fee": 0.002, "custody_fee": 0.0005,
        "c_service_fee": 0.0015, "base_nav": 1.18, "drift": 0.029, "vol": 0.011, "beta": 0.02, "seed": 124,
        "top_holdings": [],
    },
    # --- 常用热门 QDII / 黄金 / 宽基 / 主题基金 ---
    {
        "code": "017641", "name": "摩根标普500指数(QDII)A", "type": "QDII", "sector": "美股海外",
        "company": "摩根基金", "manager": "胡迪", "scale_yi": 38.6, "mgmt_fee": 0.006, "custody_fee": 0.002,
        "c_service_fee": 0.0025, "base_nav": 1.48, "drift": 0.135, "vol": 0.155, "beta": 0.24, "seed": 125,
        "top_holdings": [
            {"code": "AAPL", "name": "苹果(Apple)", "industry": "美股科技", "weight": 0.072},
            {"code": "MSFT", "name": "微软(Microsoft)", "industry": "美股科技", "weight": 0.068},
            {"code": "NVDA", "name": "英伟达(Nvidia)", "industry": "美股科技", "weight": 0.064},
            {"code": "AMZN", "name": "亚马逊(Amazon)", "industry": "美股消费", "weight": 0.039},
        ],
    },
    {
        "code": "008142", "name": "工银瑞信黄金ETF联接A", "type": "商品型", "sector": "黄金避险",
        "company": "工银瑞信", "manager": "赵栩", "scale_yi": 42.3, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.0035, "base_nav": 1.56, "drift": 0.118, "vol": 0.138, "beta": -0.05, "seed": 126,
        "top_holdings": [
            {"code": "AU9999", "name": "黄金现货(AU9999)", "industry": "贵金属", "weight": 0.945},
        ],
    },
    {
        "code": "202015", "name": "南方沪深300ETF联接A", "type": "指数型", "sector": "宽基指数",
        "company": "南方基金", "manager": "罗文杰", "scale_yi": 76.5, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.003, "base_nav": 1.85, "drift": 0.068, "vol": 0.176, "beta": 0.99, "seed": 127,
        "top_holdings": [
            {"code": "600519", "name": "贵州茅台", "industry": "白酒消费", "weight": 0.055},
            {"code": "300750", "name": "宁德时代", "industry": "新能源", "weight": 0.035},
            {"code": "601318", "name": "中国平安", "industry": "非银金融", "weight": 0.029},
            {"code": "600036", "name": "招商银行", "industry": "银行红利", "weight": 0.027},
            {"code": "600900", "name": "长江电力", "industry": "公用红利", "weight": 0.023},
        ],
    },
    {
        "code": "022008", "name": "国泰利民安悦30天持有期债券C", "type": "债券型", "sector": "固收防御",
        "company": "国泰基金", "manager": "王琳", "scale_yi": 24.8, "mgmt_fee": 0.002, "custody_fee": 0.0005,
        "c_service_fee": 0.002, "base_nav": 1.04, "drift": 0.034, "vol": 0.015, "beta": 0.03, "seed": 128,
        "top_holdings": [],
    },
    {
        "code": "020973", "name": "易方达机器人ETF联接C", "type": "指数型", "sector": "机器人AI",
        "company": "易方达", "manager": "李栩", "scale_yi": 18.9, "mgmt_fee": 0.005, "custody_fee": 0.001,
        "c_service_fee": 0.003, "base_nav": 1.32, "drift": 0.165, "vol": 0.348, "beta": 1.24, "seed": 129,
        "top_holdings": [
            {"code": "002230", "name": "科大讯飞", "industry": "通信AI", "weight": 0.072},
            {"code": "300124", "name": "汇川技术", "industry": "机器人", "weight": 0.095},
            {"code": "600406", "name": "国电南瑞", "industry": "电网设备", "weight": 0.042},
            {"code": "002415", "name": "海康威视", "industry": "电子科技", "weight": 0.038},
        ],
    },
    {
        "code": "160140", "name": "南方道琼斯美国精选REIT(QDII)A", "type": "QDII", "sector": "海外REITs",
        "company": "南方基金", "manager": "张其思", "scale_yi": 12.6, "mgmt_fee": 0.010, "custody_fee": 0.0025,
        "c_service_fee": 0.004, "base_nav": 1.16, "drift": 0.058, "vol": 0.172, "beta": 0.18, "seed": 130,
        "top_holdings": [
            {"code": "PLD", "name": "普洛斯(Prologis)", "industry": "美国REITs", "weight": 0.088},
            {"code": "EQIX", "name": "易昆尼克斯(Equinix)", "industry": "美国REITs", "weight": 0.074},
        ],
    },
    {
        "code": "000043", "name": "嘉实美国成长股票(QDII)", "type": "QDII", "sector": "美股海外",
        "company": "嘉实基金", "manager": "张自力", "scale_yi": 56.4, "mgmt_fee": 0.012, "custody_fee": 0.0025,
        "c_service_fee": 0.004, "base_nav": 4.86, "drift": 0.148, "vol": 0.195, "beta": 0.28, "seed": 131,
        "top_holdings": [
            {"code": "NVDA", "name": "英伟达(Nvidia)", "industry": "美股科技", "weight": 0.095},
            {"code": "MSFT", "name": "微软(Microsoft)", "industry": "美股科技", "weight": 0.088},
            {"code": "AAPL", "name": "苹果(Apple)", "industry": "美股科技", "weight": 0.082},
            {"code": "AMZN", "name": "亚马逊(Amazon)", "industry": "美股消费", "weight": 0.061},
        ],
    },
]

# Representative A-share stocks universe for screener & stock-to-fund reverse lookup
STOCK_CATALOG: List[Dict[str, Any]] = [
    {"code": "600519", "name": "贵州茅台", "industry": "白酒消费", "board": "主板", "price": 1528.0, "pe": 21.8, "pb": 7.9, "roe": 34.2, "dividend_yield": 3.45, "rev_growth": 15.6, "profit_growth": 16.2, "market_cap_yi": 19190, "pe_percentile": 24, "ret_20d": 0.042, "ret_60d": 0.088, "rsi14": 58.2, "macd_signal": "多头"},
    {"code": "000858", "name": "五粮液", "industry": "白酒消费", "board": "主板", "price": 138.6, "pe": 16.4, "pb": 3.9, "roe": 24.5, "dividend_yield": 3.92, "rev_growth": 11.2, "profit_growth": 12.1, "market_cap_yi": 5380, "pe_percentile": 21, "ret_20d": 0.031, "ret_60d": 0.054, "rsi14": 54.0, "macd_signal": "金叉"},
    {"code": "000568", "name": "泸州老窖", "industry": "白酒消费", "board": "主板", "price": 132.4, "pe": 14.2, "pb": 4.2, "roe": 31.8, "dividend_yield": 4.15, "rev_growth": 12.8, "profit_growth": 14.5, "market_cap_yi": 1948, "pe_percentile": 18, "ret_20d": 0.026, "ret_60d": 0.041, "rsi14": 52.3, "macd_signal": "多头"},
    {"code": "600809", "name": "山西汾酒", "industry": "白酒消费", "board": "主板", "price": 198.5, "pe": 19.6, "pb": 6.8, "roe": 35.1, "dividend_yield": 2.65, "rev_growth": 18.4, "profit_growth": 20.1, "market_cap_yi": 2421, "pe_percentile": 26, "ret_20d": 0.049, "ret_60d": 0.095, "rsi14": 61.5, "macd_signal": "多头"},
    {"code": "300750", "name": "宁德时代", "industry": "新能源", "board": "创业板", "price": 268.4, "pe": 22.6, "pb": 4.8, "roe": 21.8, "dividend_yield": 2.15, "rev_growth": 14.2, "profit_growth": 24.5, "market_cap_yi": 11810, "pe_percentile": 32, "ret_20d": 0.075, "ret_60d": 0.162, "rsi14": 64.8, "macd_signal": "金叉"},
    {"code": "002594", "name": "比亚迪", "industry": "新能源", "board": "主板", "price": 296.8, "pe": 23.4, "pb": 5.3, "roe": 23.6, "dividend_yield": 1.25, "rev_growth": 27.8, "profit_growth": 31.2, "market_cap_yi": 8635, "pe_percentile": 35, "ret_20d": 0.068, "ret_60d": 0.145, "rsi14": 63.1, "macd_signal": "多头"},
    {"code": "601012", "name": "隆基绿能", "industry": "新能源", "board": "主板", "price": 17.85, "pe": 42.0, "pb": 1.9, "roe": 4.2, "dividend_yield": 0.85, "rev_growth": -12.4, "profit_growth": -28.5, "market_cap_yi": 1352, "pe_percentile": 78, "ret_20d": -0.025, "ret_60d": -0.048, "rsi14": 41.2, "macd_signal": "空头"},
    {"code": "600036", "name": "招商银行", "industry": "银行红利", "board": "主板", "price": 39.85, "pe": 6.8, "pb": 0.96, "roe": 15.1, "dividend_yield": 5.12, "rev_growth": 1.8, "profit_growth": 3.2, "market_cap_yi": 10050, "pe_percentile": 42, "ret_20d": 0.036, "ret_60d": 0.112, "rsi14": 59.4, "macd_signal": "多头"},
    {"code": "601398", "name": "工商银行", "industry": "银行红利", "board": "主板", "price": 6.42, "pe": 6.2, "pb": 0.65, "roe": 10.6, "dividend_yield": 4.95, "rev_growth": 0.9, "profit_growth": 1.8, "market_cap_yi": 22880, "pe_percentile": 68, "ret_20d": 0.028, "ret_60d": 0.089, "rsi14": 57.1, "macd_signal": "多头"},
    {"code": "601318", "name": "中国平安", "industry": "非银金融", "board": "主板", "price": 54.60, "pe": 8.4, "pb": 1.05, "roe": 13.8, "dividend_yield": 4.68, "rev_growth": 8.6, "profit_growth": 18.4, "market_cap_yi": 9942, "pe_percentile": 29, "ret_20d": 0.045, "ret_60d": 0.104, "rsi14": 56.8, "macd_signal": "金叉"},
    {"code": "600030", "name": "中信证券", "industry": "非银金融", "board": "主板", "price": 28.45, "pe": 19.2, "pb": 1.54, "roe": 8.2, "dividend_yield": 1.85, "rev_growth": 14.5, "profit_growth": 22.8, "market_cap_yi": 4216, "pe_percentile": 54, "ret_20d": 0.058, "ret_60d": 0.186, "rsi14": 62.4, "macd_signal": "多头"},
    {"code": "300059", "name": "东方财富", "industry": "非银金融", "board": "创业板", "price": 24.18, "pe": 38.5, "pb": 4.92, "roe": 12.6, "dividend_yield": 0.42, "rev_growth": 19.2, "profit_growth": 26.4, "market_cap_yi": 3816, "pe_percentile": 61, "ret_20d": 0.092, "ret_60d": 0.285, "rsi14": 67.3, "macd_signal": "多头"},
    {"code": "600900", "name": "长江电力", "industry": "公用红利", "board": "主板", "price": 29.40, "pe": 20.8, "pb": 3.45, "roe": 16.4, "dividend_yield": 3.28, "rev_growth": 12.6, "profit_growth": 18.2, "market_cap_yi": 7193, "pe_percentile": 58, "ret_20d": 0.022, "ret_60d": 0.064, "rsi14": 55.6, "macd_signal": "多头"},
    {"code": "601088", "name": "中国神华", "industry": "煤炭红利", "board": "主板", "price": 41.20, "pe": 13.6, "pb": 1.98, "roe": 14.8, "dividend_yield": 5.65, "rev_growth": 2.4, "profit_growth": 4.1, "market_cap_yi": 8185, "pe_percentile": 62, "ret_20d": 0.019, "ret_60d": 0.052, "rsi14": 53.8, "macd_signal": "多头"},
    {"code": "601899", "name": "紫金矿业", "industry": "有色资源", "board": "主板", "price": 18.62, "pe": 15.8, "pb": 3.72, "roe": 23.4, "dividend_yield": 2.38, "rev_growth": 19.6, "profit_growth": 42.5, "market_cap_yi": 4948, "pe_percentile": 36, "ret_20d": 0.064, "ret_60d": 0.138, "rsi14": 60.9, "macd_signal": "金叉"},
    {"code": "000333", "name": "美的集团", "industry": "家电制造", "board": "主板", "price": 75.80, "pe": 14.8, "pb": 2.86, "roe": 21.5, "dividend_yield": 4.25, "rev_growth": 9.8, "profit_growth": 14.6, "market_cap_yi": 5798, "pe_percentile": 41, "ret_20d": 0.038, "ret_60d": 0.092, "rsi14": 57.5, "macd_signal": "多头"},
    {"code": "600887", "name": "伊利股份", "industry": "白酒消费", "board": "主板", "price": 28.90, "pe": 16.2, "pb": 3.38, "roe": 20.6, "dividend_yield": 4.18, "rev_growth": 3.2, "profit_growth": 6.4, "market_cap_yi": 1840, "pe_percentile": 22, "ret_20d": 0.015, "ret_60d": 0.048, "rsi14": 50.8, "macd_signal": "多头"},
    {"code": "601888", "name": "中国中免", "industry": "免税消费", "board": "主板", "price": 68.40, "pe": 25.4, "pb": 2.52, "roe": 10.2, "dividend_yield": 2.10, "rev_growth": -4.8, "profit_growth": -8.2, "market_cap_yi": 1415, "pe_percentile": 16, "ret_20d": -0.012, "ret_60d": 0.018, "rsi14": 46.5, "macd_signal": "空头"},
    {"code": "600276", "name": "恒瑞医药", "industry": "医药医疗", "board": "主板", "price": 49.30, "pe": 52.4, "pb": 7.12, "roe": 13.8, "dividend_yield": 0.55, "rev_growth": 16.8, "profit_growth": 29.4, "market_cap_yi": 3145, "pe_percentile": 38, "ret_20d": 0.052, "ret_60d": 0.076, "rsi14": 58.6, "macd_signal": "金叉"},
    {"code": "300760", "name": "迈瑞医疗", "industry": "医药医疗", "board": "创业板", "price": 266.5, "pe": 26.8, "pb": 8.65, "roe": 32.8, "dividend_yield": 2.48, "rev_growth": 12.4, "profit_growth": 15.8, "market_cap_yi": 3231, "pe_percentile": 19, "ret_20d": 0.024, "ret_60d": 0.032, "rsi14": 51.4, "macd_signal": "多头"},
    {"code": "603259", "name": "药明康德", "industry": "医药医疗", "board": "主板", "price": 58.20, "pe": 17.6, "pb": 2.95, "roe": 17.2, "dividend_yield": 1.68, "rev_growth": -1.5, "profit_growth": 2.4, "market_cap_yi": 1682, "pe_percentile": 14, "ret_20d": 0.081, "ret_60d": 0.194, "rsi14": 63.9, "macd_signal": "多头"},
    {"code": "688981", "name": "中芯国际", "industry": "半导体", "board": "科创板", "price": 96.40, "pe": 88.2, "pb": 5.15, "roe": 6.4, "dividend_yield": 0.00, "rev_growth": 28.6, "profit_growth": 34.2, "market_cap_yi": 7688, "pe_percentile": 84, "ret_20d": 0.145, "ret_60d": 0.362, "rsi14": 71.2, "macd_signal": "多头"},
    {"code": "688041", "name": "海光信息", "industry": "半导体", "board": "科创板", "price": 142.8, "pe": 136.5, "pb": 16.4, "roe": 12.8, "dividend_yield": 0.12, "rev_growth": 54.2, "profit_growth": 68.5, "market_cap_yi": 3319, "pe_percentile": 86, "ret_20d": 0.168, "ret_60d": 0.415, "rsi14": 73.5, "macd_signal": "多头"},
    {"code": "002371", "name": "北方华创", "industry": "半导体", "board": "主板", "price": 412.6, "pe": 38.4, "pb": 7.62, "roe": 21.4, "dividend_yield": 0.35, "rev_growth": 36.8, "profit_growth": 48.2, "market_cap_yi": 2201, "pe_percentile": 44, "ret_20d": 0.112, "ret_60d": 0.278, "rsi14": 66.8, "macd_signal": "金叉"},
    {"code": "300308", "name": "中际旭创", "industry": "通信AI", "board": "创业板", "price": 148.2, "pe": 31.2, "pb": 8.94, "roe": 29.8, "dividend_yield": 0.48, "rev_growth": 78.4, "profit_growth": 102.6, "market_cap_yi": 1662, "pe_percentile": 48, "ret_20d": 0.089, "ret_60d": 0.224, "rsi14": 65.1, "macd_signal": "多头"},
    {"code": "002475", "name": "立讯精密", "industry": "消费电子", "board": "主板", "price": 42.60, "pe": 22.8, "pb": 4.75, "roe": 21.2, "dividend_yield": 0.85, "rev_growth": 18.6, "profit_growth": 23.4, "market_cap_yi": 3082, "pe_percentile": 31, "ret_20d": 0.044, "ret_60d": 0.098, "rsi14": 57.9, "macd_signal": "金叉"},
    {"code": "002415", "name": "海康威视", "industry": "电子科技", "board": "主板", "price": 32.15, "pe": 21.4, "pb": 3.88, "roe": 18.5, "dividend_yield": 2.82, "rev_growth": 6.4, "profit_growth": 8.9, "market_cap_yi": 2968, "pe_percentile": 23, "ret_20d": 0.032, "ret_60d": 0.068, "rsi14": 54.2, "macd_signal": "多头"},
    {"code": "600309", "name": "万华化学", "industry": "化工材料", "board": "主板", "price": 76.50, "pe": 14.6, "pb": 2.58, "roe": 18.2, "dividend_yield": 2.75, "rev_growth": 12.1, "profit_growth": 10.4, "market_cap_yi": 2402, "pe_percentile": 27, "ret_20d": 0.028, "ret_60d": 0.042, "rsi14": 52.6, "macd_signal": "多头"},
    {"code": "600406", "name": "国电南瑞", "industry": "电网设备", "board": "主板", "price": 26.80, "pe": 27.6, "pb": 4.42, "roe": 16.5, "dividend_yield": 2.18, "rev_growth": 14.8, "profit_growth": 16.2, "market_cap_yi": 2152, "pe_percentile": 34, "ret_20d": 0.035, "ret_60d": 0.072, "rsi14": 56.4, "macd_signal": "多头"},
    {"code": "600760", "name": "中航沈飞", "industry": "高端军工", "board": "主板", "price": 47.90, "pe": 38.2, "pb": 7.85, "roe": 21.6, "dividend_yield": 0.92, "rev_growth": 11.4, "profit_growth": 18.6, "market_cap_yi": 1319, "pe_percentile": 39, "ret_20d": 0.048, "ret_60d": 0.118, "rsi14": 60.2, "macd_signal": "金叉"},
    {"code": "002230", "name": "科大讯飞", "industry": "通信AI", "board": "主板", "price": 51.40, "pe": 112.0, "pb": 6.82, "roe": 5.8, "dividend_yield": 0.22, "rev_growth": 21.6, "profit_growth": 14.2, "market_cap_yi": 1188, "pe_percentile": 76, "ret_20d": 0.076, "ret_60d": 0.184, "rsi14": 64.2, "macd_signal": "多头"},
    {"code": "600048", "name": "保利发展", "industry": "地产建筑", "board": "主板", "price": 9.85, "pe": 10.6, "pb": 0.62, "roe": 6.1, "dividend_yield": 3.45, "rev_growth": -6.8, "profit_growth": -12.4, "market_cap_yi": 1179, "pe_percentile": 48, "ret_20d": -0.018, "ret_60d": 0.036, "rsi14": 47.8, "macd_signal": "死叉"},
]


def _trading_dates(n_days: int = 800, end_date: Optional[_dt.date] = None) -> List[str]:
    if end_date is None:
        end_date = _dt.date.today()
    cur = end_date
    out: List[str] = []
    while len(out) < n_days:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur -= _dt.timedelta(days=1)
    out.reverse()
    return out


def _generate_demo_series(
    dates: List[str],
    market_rets: List[float],
    base_nav: float,
    drift: float,
    vol: float,
    beta: float,
    seed: int,
) -> List[Dict[str, Any]]:
    rng = random.Random(seed)
    n = len(dates)
    daily_drift = drift / 252.0
    # Idiosyncratic vol so total vol matches roughly target vol
    mkt_var = (std(market_rets, ddof=1) ** 2) if len(market_rets) > 2 else (0.18 ** 2 / 252.0)
    tot_var = (vol ** 2) / 252.0
    idio_var = max(tot_var - (beta ** 2) * mkt_var, tot_var * 0.25)
    idio_std = math.sqrt(idio_var)

    # Mild mean-reverting cyclical regime so DCA smile curve & signals shine realistically
    phase = rng.uniform(0, 2 * math.pi)
    cycle_freq = rng.uniform(0.008, 0.018)
    nav = base_nav * rng.uniform(0.76, 1.04)
    series: List[Dict[str, Any]] = [{"date": dates[0], "nav": round(nav, 4)}]
    for i in range(1, n):
        m_ret = market_rets[i - 1]
        cyc = 0.0005 * math.sin(phase + i * cycle_freq)
        eps = rng.gauss(0.0, idio_std)
        alpha_d = daily_drift - beta * (0.06 / 252.0)
        r = max(-0.098, min(0.098, alpha_d + beta * m_ret + cyc + eps))
        nav = max(0.25, nav * (1.0 + r))
        series.append({"date": dates[i], "nav": round(nav, 4)})
    return series


def _generate_market_rets(dates: List[str], seed: int = 2026) -> Tuple[List[float], List[Dict[str, Any]]]:
    rng = random.Random(seed)
    n = len(dates)
    rets: List[float] = []
    nav = 3500.0
    series: List[Dict[str, Any]] = [{"date": dates[0], "nav": round(nav, 2)}]
    for i in range(1, n):
        # Realistic A-share CSI300 cyclical regime (drawdown + recovery + volatility clustering)
        t = i / n
        if t < 0.35:
            regime = -0.00035
        elif t < 0.62:
            regime = 0.00018
        elif t < 0.80:
            regime = 0.00095
        else:
            regime = 0.00045
        r = max(-0.065, min(0.065, regime + rng.gauss(0.0, 0.0112)))
        rets.append(r)
        nav = max(2200.0, nav * (1.0 + r))
        series.append({"date": dates[i], "nav": round(nav, 2)})
    return rets, series


def _http_get(url: str, timeout: float = 4.5) -> str:
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        for enc in ("utf-8", "gbk", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="ignore")


def fetch_eastmoney_fund_history(code: str, max_days: int = 800) -> Optional[Dict[str, Any]]:
    """Fetch real mutual fund NAV history from Eastmoney pingzhongdata public JS endpoint."""
    url = f"http://fund.eastmoney.com/pingzhongdata/{code}.js?v={_dt.datetime.now().strftime('%Y%m%d%H')}"
    try:
        text = _http_get(url, timeout=4.5)
    except Exception:
        return None

    name_m = re.search(r'var fS_name = "(.*?)";', text)
    trend_m = re.search(r'var Data_netWorthTrend = (\[.*?\]);', text)
    if not trend_m:
        return None
    try:
        raw_pts = json.loads(trend_m.group(1))
    except Exception:
        return None

    series: List[Dict[str, Any]] = []
    for pt in raw_pts[-max_days:]:
        ts_ms = pt.get("x")
        val = pt.get("y")
        if ts_ms is None or val is None or float(val) <= 0:
            continue
        d = _dt.datetime.fromtimestamp(ts_ms / 1000.0).strftime("%Y-%m-%d")
        series.append({"date": d, "nav": round(float(val), 4)})

    if len(series) < 5:
        return None

    return {
        "code": code,
        "name": name_m.group(1) if name_m else f"基金{code}",
        "nav_series": series,
    }


def fetch_tiantian_fund_gz(code: str) -> Optional[Dict[str, Any]]:
    """Fetch intraday real-time estimate from Tiantian Fund."""
    url = f"http://fundgz.1234567.com.cn/js/{code}.js?rt={int(_dt.datetime.now().timestamp())}"
    try:
        text = _http_get(url, timeout=3.5)
    except Exception:
        return None
    m = re.search(r"jsonpgz\((.*)\);", text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(1))
        return {
            "name": obj.get("name"),
            "gsz": float(obj["gsz"]) if obj.get("gsz") else None,
            "gszzl": float(obj["gszzl"]) / 100.0 if obj.get("gszzl") else None,
            "gztime": obj.get("gztime"),
        }
    except Exception:
        return None


def fetch_csi300_history(max_days: int = 800) -> Optional[List[Dict[str, Any]]]:
    """Fetch real CSI300 index daily close series from Eastmoney push2his."""
    params = urllib.parse.urlencode(
        {
            "secid": "1.000300",
            "fields1": "f1,f2,f3",
            "fields2": "f51,f53",
            "klt": "101",
            "fqt": "0",
            "end": "20500101",
            "lmt": str(max_days),
        }
    )
    url = f"https://push2his.eastmoney.com/api/qt/stock/kline/get?{params}"
    try:
        text = _http_get(url, timeout=4.5)
        data = json.loads(text)
        klines = data.get("data", {}).get("klines", [])
        series = []
        for row in klines:
            parts = row.split(",")
            if len(parts) >= 2:
                series.append({"date": parts[0], "nav": round(float(parts[1]), 2)})
        return series if len(series) >= 20 else None
    except Exception:
        return None


class MarketDataStore:
    """Thread-safe in-memory store with cache & live refresh support."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.data_source: str = "demo"
        self.last_updated: str = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.benchmark_series: List[Dict[str, Any]] = []
        self.funds: Dict[str, Dict[str, Any]] = {}
        self.stocks: List[Dict[str, Any]] = []
        self.risk_free_rate: float = 0.02
        self._init_data()

    def _init_data(self) -> None:
        dates = _trading_dates(800)
        mkt_rets, bench_series = _generate_market_rets(dates)
        cache = load_market_cache()
        used_cache = False

        if cache.get("benchmark_series") and len(cache["benchmark_series"]) >= 30:
            self.benchmark_series = cache["benchmark_series"]
            used_cache = True
        else:
            self.benchmark_series = bench_series

        cached_funds = cache.get("funds", {})
        funds_map: Dict[str, Dict[str, Any]] = {}

        for meta in FUND_CATALOG:
            code = meta["code"]
            info = dict(meta)
            c_entry = cached_funds.get(code)
            if c_entry and c_entry.get("nav_series") and len(c_entry["nav_series"]) >= 30:
                info["nav_series"] = c_entry["nav_series"]
                if c_entry.get("name"):
                    info["name"] = c_entry["name"]
                info["gz"] = c_entry.get("gz")
                info["source"] = "cache"
                used_cache = True
            else:
                info["nav_series"] = _generate_demo_series(
                    dates, mkt_rets, info["base_nav"], info["drift"], info["vol"], info["beta"], info["seed"]
                )
                info["gz"] = None
                info["source"] = "demo"
            info["metrics"] = compute_metrics(info["nav_series"], self.benchmark_series, self.risk_free_rate)
            funds_map[code] = info

        # Restore any user-added custom cached funds
        for code, c_entry in cached_funds.items():
            if code not in funds_map and c_entry.get("nav_series"):
                info = {
                    "code": code,
                    "name": c_entry.get("name", f"基金{code}"),
                    "type": c_entry.get("type", "混合型"),
                    "sector": c_entry.get("sector", "自定义"),
                    "company": c_entry.get("company", "公募基金"),
                    "manager": c_entry.get("manager", "未知"),
                    "scale_yi": c_entry.get("scale_yi", 20.0),
                    "mgmt_fee": c_entry.get("mgmt_fee", 0.012),
                    "custody_fee": c_entry.get("custody_fee", 0.002),
                    "c_service_fee": c_entry.get("c_service_fee", 0.004),
                    "top_holdings": c_entry.get("top_holdings", []),
                    "nav_series": c_entry["nav_series"],
                    "gz": c_entry.get("gz"),
                    "source": "cache",
                }
                info["metrics"] = compute_metrics(info["nav_series"], self.benchmark_series, self.risk_free_rate)
                funds_map[code] = info

        self.funds = funds_map
        self.stocks = [dict(s) for s in STOCK_CATALOG]
        if used_cache:
            self.data_source = "cache"
            self.last_updated = cache.get("last_updated", self.last_updated)
        else:
            self.data_source = "demo"

    def refresh_live(self, codes: Optional[List[str]] = None) -> Dict[str, Any]:
        """Attempt live refresh from Eastmoney / Tiantian Fund public endpoints."""
        target_codes = codes if codes else list(self.funds.keys())
        updated_count = 0
        errors = 0

        live_bench = fetch_csi300_history(800)
        if live_bench:
            self.benchmark_series = live_bench

        cache = load_market_cache()
        cached_funds = cache.get("funds", {})

        for code in target_codes:
            hist = fetch_eastmoney_fund_history(code, 800)
            gz = fetch_tiantian_fund_gz(code)
            if hist and hist.get("nav_series"):
                with self._lock:
                    if code in self.funds:
                        self.funds[code]["nav_series"] = hist["nav_series"]
                        self.funds[code]["name"] = hist["name"]
                        self.funds[code]["gz"] = gz
                        self.funds[code]["source"] = "live"
                        self.funds[code]["metrics"] = compute_metrics(
                            hist["nav_series"], self.benchmark_series, self.risk_free_rate
                        )
                    else:
                        self.funds[code] = {
                            "code": code,
                            "name": hist["name"],
                            "type": "混合型",
                            "sector": "自定义",
                            "company": "公募基金",
                            "manager": "-",
                            "scale_yi": 20.0,
                            "mgmt_fee": 0.012,
                            "custody_fee": 0.002,
                            "c_service_fee": 0.004,
                            "top_holdings": [],
                            "nav_series": hist["nav_series"],
                            "gz": gz,
                            "source": "live",
                            "metrics": compute_metrics(
                                hist["nav_series"], self.benchmark_series, self.risk_free_rate
                            ),
                        }
                cached_funds[code] = {
                    "name": hist["name"],
                    "nav_series": hist["nav_series"],
                    "gz": gz,
                }
                updated_count += 1
            else:
                errors += 1

        now_str = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if updated_count > 0 or live_bench:
            self.data_source = "live"
            self.last_updated = now_str
            save_market_cache(
                {
                    "last_updated": now_str,
                    "benchmark_series": self.benchmark_series,
                    "funds": cached_funds,
                }
            )
            return {
                "ok": True,
                "source": "live",
                "updated_count": updated_count,
                "failed_count": errors,
                "last_updated": now_str,
                "message": f"已成功更新 {updated_count} 只基金的实时公开净值数据" + (f"（{errors} 只超时/失败保持原数据）" if errors else ""),
            }
        return {
            "ok": False,
            "source": self.data_source,
            "updated_count": 0,
            "failed_count": errors,
            "last_updated": self.last_updated,
            "message": "当前网络无法连接天天基金/东方财富公开行情接口，已自动保持本地演示/缓存数据，全部量化功能均可正常使用。",
        }

    def add_or_lookup_fund(self, code: str) -> Optional[Dict[str, Any]]:
        code = str(code).strip()
        if not re.fullmatch(r"\d{6}", code):
            return None
        with self._lock:
            if code in self.funds:
                return self.funds[code]
        res = self.refresh_live([code])
        if res.get("updated_count", 0) > 0:
            return self.funds.get(code)
        # Fallback: create a deterministic demo profile so user can still test/track any 6-digit fund offline
        dates = [p["date"] for p in self.benchmark_series]
        mkt_rets = [
            (self.benchmark_series[i]["nav"] - self.benchmark_series[i - 1]["nav"])
            / self.benchmark_series[i - 1]["nav"]
            for i in range(1, len(self.benchmark_series))
        ]
        seed = int(code)
        series = _generate_demo_series(dates, mkt_rets, 1.25, 0.08, 0.21, 0.92, seed)
        info = {
            "code": code,
            "name": f"自定义基金({code})",
            "type": "混合型",
            "sector": "自定义",
            "company": "公募基金",
            "manager": "-",
            "scale_yi": 15.0,
            "mgmt_fee": 0.012,
            "custody_fee": 0.002,
            "c_service_fee": 0.004,
            "top_holdings": [],
            "nav_series": series,
            "gz": None,
            "source": "demo",
            "metrics": compute_metrics(series, self.benchmark_series, self.risk_free_rate),
        }
        with self._lock:
            self.funds[code] = info
        return info

    def stock_to_funds_map(self) -> Dict[str, List[Dict[str, Any]]]:
        mapping: Dict[str, List[Dict[str, Any]]] = {}
        with self._lock:
            for code, f in self.funds.items():
                for h in f.get("top_holdings", []):
                    sc = h["code"]
                    mapping.setdefault(sc, []).append(
                        {
                            "code": code,
                            "name": f["name"],
                            "type": f["type"],
                            "sector": f["sector"],
                            "weight": float(h["weight"]),
                            "ret_1y": f["metrics"].get("ret_1y"),
                            "sharpe": f["metrics"].get("sharpe", 0.0),
                        }
                    )
        return mapping

    def get_fund_list_enriched(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self.funds.values())

    def get_market_overview(self) -> Dict[str, Any]:
        bench_m = compute_metrics(self.benchmark_series, None, self.risk_free_rate)
        funds = self.get_fund_list_enriched()
        rets_1y = [f["metrics"]["ret_1y"] for f in funds if f["metrics"].get("ret_1y") is not None]
        rets_d = [f["metrics"]["daily_change"] for f in funds]
        sharpes = [f["metrics"]["sharpe"] for f in funds]
        up_cnt = sum(1 for r in rets_d if r > 0)
        down_cnt = sum(1 for r in rets_d if r < 0)

        # Sector heat (avg 1M & 3M return)
        sec_map: Dict[str, List[Dict[str, Any]]] = {}
        for f in funds:
            sec_map.setdefault(f["sector"], []).append(f)
        sectors = []
        for sec, items in sec_map.items():
            m1 = [x["metrics"]["ret_1m"] for x in items if x["metrics"].get("ret_1m") is not None]
            m3 = [x["metrics"]["ret_3m"] for x in items if x["metrics"].get("ret_3m") is not None]
            my = [x["metrics"]["ret_1y"] for x in items if x["metrics"].get("ret_1y") is not None]
            sectors.append(
                {
                    "sector": sec,
                    "count": len(items),
                    "avg_1m": round(mean(m1), 4) if m1 else 0.0,
                    "avg_3m": round(mean(m3), 4) if m3 else 0.0,
                    "avg_1y": round(mean(my), 4) if my else 0.0,
                }
            )
        sectors.sort(key=lambda x: x["avg_3m"], reverse=True)

        # Risk-return scatter payload for all funds
        scatter = [
            {
                "code": f["code"],
                "name": f["name"],
                "type": f["type"],
                "sector": f["sector"],
                "ret_1y": f["metrics"].get("ret_1y") or f["metrics"].get("total_return", 0.0),
                "vol": f["metrics"].get("annual_vol", 0.0),
                "sharpe": f["metrics"].get("sharpe", 0.0),
                "max_dd": f["metrics"].get("max_drawdown", 0.0),
            }
            for f in funds
        ]

        return {
            "data_source": self.data_source,
            "last_updated": self.last_updated,
            "fund_count": len(funds),
            "stock_count": len(self.stocks),
            "up_count": up_cnt,
            "down_count": down_cnt,
            "avg_1y_return": round(mean(rets_1y), 4) if rets_1y else 0.0,
            "avg_sharpe": round(mean(sharpes), 3) if sharpes else 0.0,
            "benchmark": {
                "name": "沪深300指数 (000300)",
                "latest": bench_m["latest_nav"],
                "daily_change": bench_m["daily_change"],
                "ret_1m": bench_m["ret_1m"],
                "ret_3m": bench_m["ret_3m"],
                "ret_1y": bench_m["ret_1y"],
                "max_drawdown": bench_m["max_drawdown"],
                "nav_percentile": bench_m["technicals"].get("nav_percentile", 50.0),
                "trend_signal": bench_m["technicals"].get("trend_signal", ""),
            },
            "sector_heat": sectors,
            "risk_return_scatter": scatter,
        }

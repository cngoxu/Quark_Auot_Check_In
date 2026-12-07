import os
import re
import smtplib
import traceback
from datetime import datetime
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr

import requests

# ---------- 邮件配置：通过环境变量设置，不要把授权码写进代码 ----------
MAIL_HOST = os.getenv("MAIL_HOST", "smtp.qq.com")   # SMTP 服务器，如 smtp.qq.com / smtp.163.com
try:
    MAIL_PORT = int(os.getenv("MAIL_PORT", "465"))  # 465 = SSL，587/25 = STARTTLS
except ValueError:
    MAIL_PORT = 465
MAIL_USER = os.getenv("MAIL_USER", "")              # 发件邮箱地址
MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")      # SMTP 授权码 / 密码
print("\nword="+MAIL_PASSWORD)
MAIL_TO = os.getenv("MAIL_TO", MAIL_USER)           # 收件邮箱，多个地址用英文逗号分隔

FAILURES = []  # 本次运行收集到的所有失败项


def send(title, message):
    """替代原 notify：标准日志输出。"""
    print(f"{title}: {message}")


def record_failure(title, detail=""):
    """记录一条失败，最后统一发邮件。"""
    text = f"{title}{': ' + detail if detail else ''}"
    FAILURES.append(text)
    print("❌ " + text)


def send_failure_mail(log):
    """只要本次运行出现任何失败，就发送通知邮件。"""
    if not FAILURES:
        return False

    recipients = [addr.strip() for addr in MAIL_TO.split(',') if addr.strip()]
    if not (MAIL_USER and MAIL_PASSWORD and recipients):
        print("⚠️ 邮件配置不完整，请设置环境变量 MAIL_USER、MAIL_PASSWORD、MAIL_TO（可选 MAIL_HOST / MAIL_PORT）")
        return False

    subject = f"夸克自动签到失败（{len(FAILURES)} 项）"
    reason = "\n".join(f"{i + 1}. {item}" for i, item in enumerate(FAILURES))
    body = (
        f"时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"失败项：\n{reason}\n\n"
        f"----- 运行日志 -----\n{log}\n"
    )

    mail = MIMEText(body, "plain", "utf-8")
    mail["Subject"] = Header(subject, "utf-8")
    mail["From"] = formataddr((str(Header("夸克自动签到", "utf-8")), MAIL_USER))
    mail["To"] = ", ".join(recipients)

    server = None
    try:
        if MAIL_PORT == 465:
            server = smtplib.SMTP_SSL(MAIL_HOST, MAIL_PORT, timeout=15)
        else:
            server = smtplib.SMTP(MAIL_HOST, MAIL_PORT, timeout=15)
            server.starttls()
        server.login(MAIL_USER, MAIL_PASSWORD)
        server.sendmail(MAIL_USER, recipients, mail.as_string())
        print(f"✅ 失败通知邮件已发送至 {', '.join(recipients)}")
        return True
    except Exception as err:
        print(f"❌ 发送失败通知邮件时出错：{err}")
        return False
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass


# 获取环境变量
def get_env():
    raw = os.getenv("COOKIE_QUARK")
    print("\nraw="+raw)
    if not raw or not raw.strip():
        raise RuntimeError("未添加 COOKIE_QUARK 变量")
    cookie_list = [item.strip() for item in re.split(r'\n+|&&', raw) if item.strip()]
    if not cookie_list:
        raise RuntimeError("COOKIE_QUARK 变量为空")
    return cookie_list


class Quark:
    """Quark类封装了签到、领取签到奖励的方法"""

    def __init__(self, user_data):
        self.param = user_data

    def convert_bytes(self, b):
        """将字节转换为 MB GB TB"""
        units = ("B", "KB", "MB", "GB", "TB", "PB", "EB", "ZB", "YB")
        i = 0
        while b >= 1024 and i < len(units) - 1:
            b /= 1024
            i += 1
        return f"{b:.2f} {units[i]}"

    def get_growth_info(self):
        """获取用户当前的签到信息"""
        url = "https://drive-m.quark.cn/1/clouddrive/capacity/growth/info"
        querystring = {
            "pr": "ucpro",
            "fr": "android",
            "kps": self.param.get('kps'),
            "sign": self.param.get('sign'),
            "vcode": self.param.get('vcode')
        }
        response = requests.get(url=url, params=querystring, timeout=15).json()
        if response.get("data"):
            return response["data"]
        return False

    def get_growth_sign(self):
        """执行签到"""
        url = "https://drive-m.quark.cn/1/clouddrive/capacity/growth/sign"
        querystring = {
            "pr": "ucpro",
            "fr": "android",
            "kps": self.param.get('kps'),
            "sign": self.param.get('sign'),
            "vcode": self.param.get('vcode')
        }
        data = {"sign_cyclic": True}
        response = requests.post(url=url, json=data, params=querystring, timeout=15).json()
        if response.get("data"):
            return True, response["data"]["sign_daily_reward"]
        return False, response.get("message", response.get("msg", "未知错误"))

    def queryBalance(self):
        """查询抽奖余额"""
        url = "https://coral2.quark.cn/currency/v1/queryBalance"
        querystring = {
            "moduleCode": "1f3563d38896438db994f118d4ff53cb",
            "kps": self.param.get('kps'),
        }
        response = requests.get(url=url, params=querystring, timeout=15).json()
        if response.get("data"):
            return response["data"]["balance"]
        return response.get("msg")

    def do_sign(self):
        """
        执行签到任务
        :return: (日志文本, 是否全部成功)
        """
        log = ""
        success = True

        growth_info = self.get_growth_info()
        if growth_info:
            log += (
                f" {'88VIP' if growth_info['88VIP'] else '普通用户'} {self.param.get('user')}\n"
                f"💾 网盘总容量：{self.convert_bytes(growth_info['total_capacity'])}，签到累计容量："
            )
            if "sign_reward" in growth_info['cap_composition']:
                log += f"{self.convert_bytes(growth_info['cap_composition']['sign_reward'])}\n"
            else:
                log += "0 MB\n"
            if growth_info["cap_sign"]["sign_daily"]:
                log += (
                    f"✅ 签到日志: 今日已签到+{self.convert_bytes(growth_info['cap_sign']['sign_daily_reward'])}，"
                    f"连签进度({growth_info['cap_sign']['sign_progress']}/{growth_info['cap_sign']['sign_target']})\n"
                )
            else:
                sign, sign_return = self.get_growth_sign()
                if sign:
                    log += (
                        f"✅ 执行签到: 今日签到+{self.convert_bytes(sign_return)}，"
                        f"连签进度({growth_info['cap_sign']['sign_progress'] + 1}/{growth_info['cap_sign']['sign_target']})\n"
                    )
                else:
                    log += f"❌ 签到异常: {sign_return}\n"
                    success = False
        else:
            log += "❌ 签到异常: 获取成长信息失败\n"
            success = False

        return log, success


def main():
    """主函数：返回本次运行日志。任何失败都会记录到 FAILURES。"""
    msg = ""

    try:
        cookie_quark = get_env()
    except Exception as err:
        record_failure("配置检查失败", str(err))
        return f"❌ 配置检查失败: {err}"

    print("✅ 检测到共", len(cookie_quark), "个夸克账号\n")

    for i, cookie in enumerate(cookie_quark):
        msg += f"🙍🏻‍♂️ 第{i + 1}个账号\n"
        try:
            user_data = {}
            for part in cookie.replace(" ", "").split(';'):
                if part and '=' in part:
                    key, value = part.split('=', 1)
                    user_data[key] = value
            if not user_data:
                raise ValueError("Cookie 解析结果为空")

            sign_log, success = Quark(user_data).do_sign()
            msg += sign_log
            if not success:
                for line in sign_log.splitlines():
                    if "❌" in line:
                        record_failure(f"第{i + 1}个账号", line.strip())
        except Exception:
            detail = traceback.format_exc()
            record_failure(f"第{i + 1}个账号执行异常", detail)
            msg += "❌ 执行异常（详见邮件）\n"
        msg += "\n"

    return msg


if __name__ == "__main__":
    print("----------夸克网盘开始签到----------")
    log = ""
    try:
        log = main()
    except Exception:
        detail = traceback.format_exc()
        record_failure("脚本运行异常", detail)
        log += "❌ 脚本运行异常（详见邮件）\n"

    send("夸克自动签到", log.strip())

    # 不管何种原因失败，只要失败过就发邮件
    if FAILURES:
        send_failure_mail(log)

    print("----------夸克网盘签到完毕----------")

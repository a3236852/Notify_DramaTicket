async function initLIFF() {
    try {
        await liff.init({
            liffId: "2010061140-65QuGbmj"
        })

        // 取得使用者資料
        const profile = await liff.getProfile()
        const userId = profile.userId
        const name = profile.displayName
        
        //跳轉
        const res = await fetch(`/api/liff-login?user_id=${userId}&user_name=${encodeURIComponent(name)}`)
        const data = await res.json()


        document.getElementById("userInfo").innerHTML = `
            <h1>驗證成功!!</h1>
        `

         window.location.href = data.redirect

    } catch (err) {
        console.error("LIFF error:", err)
        document.body.innerHTML = "機器未執行或驗證失敗"
    }
}

initLIFF()